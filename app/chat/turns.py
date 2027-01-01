from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.agent import TurnResult
from app.chat.history import append
from app.db.models import PendingQuestion, Turn
from app.settings import LIMITS, PRIVACY_NOTICE_VERSION
from app.tools.context import ToolContext
from app.tools.questions import answer_question
from app.tools.types import QuestionNotAnswerable, QuestionNotFound

logger = logging.getLogger(__name__)


class TurnLost(Exception):
    pass


class KeyReused(Exception):
    pass


class RetryExpired(Exception):
    pass


class TooManyWaiting(Exception):
    pass


@dataclass(frozen=True)
class ClaimedTurn:
    id: int
    attempt: int
    tries: int
    user_id: str
    received_at: datetime
    utterance: str
    question_id: int | None


def _insert(
    session: Session, user_id: str, key: UUID, received_at: datetime, question_id: int | None = None
) -> int | None:
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:u, 0))"), {"u": user_id})
    turn_id = session.execute(
        text(
            "INSERT INTO turns (user_id, request_key, kind, question_id, received_at)"
            " VALUES (:u, :k, :kind, :q, :r) ON CONFLICT DO NOTHING RETURNING id"
        ),
        {"u": user_id, "k": key, "kind": "chat" if question_id is None else "answer", "q": question_id, "r": received_at},
    ).scalar_one_or_none()
    if turn_id is not None and _count_open(session, user_id) > LIMITS.turn_max_open:
        raise TooManyWaiting
    return turn_id


def _count_open(session: Session, user_id: str) -> int:
    return session.execute(
        text("SELECT count(*) FROM turns WHERE user_id = :u AND status IN ('queued', 'running')"), {"u": user_id}
    ).scalar_one()


def _already_sent(session: Session, user_id: str, key: UUID) -> tuple[int | None, str] | None:
    sent = session.execute(
        text(
            "SELECT t.question_id, m.content FROM turns t"
            " JOIN chat_messages m ON m.turn_id = t.id AND m.role = 'user'"
            " WHERE t.user_id = :u AND t.request_key = :k"
        ),
        {"u": user_id, "k": key},
    ).one_or_none()
    return None if sent is None else (sent.question_id, sent.content)


def accept(session: Session, user_id: str, key: UUID, utterance: str, received_at: datetime) -> bool:
    turn_id = _insert(session, user_id, key, received_at)
    if turn_id is not None:
        append(session, user_id, "user", utterance, turn_id=turn_id)
        return _count_open(session, user_id) == 1
    if _already_sent(session, user_id, key) != (None, utterance):
        raise KeyReused
    return False


def accept_answer(
    session: Session, user_id: str, key: UUID, question_id: int, answer: str, received_at: datetime
) -> bool:
    question = session.get(PendingQuestion, question_id)
    if question is None or question.user_id != user_id:
        raise QuestionNotFound("question_not_found")
    turn_id = _insert(session, user_id, key, received_at, question_id)
    if turn_id is not None:
        ctx = ToolContext(session, question.session_id, user_id, received_at=received_at)
        answer_question(ctx, question_id, answer)
        append(session, user_id, "user", answer, question_id=question_id, turn_id=turn_id)
        return _count_open(session, user_id) == 1
    sent = _already_sent(session, user_id, key)
    if sent is None:
        raise QuestionNotAnswerable("already_answered")
    if sent != (question_id, answer):
        raise KeyReused
    return False


def find(session: Session, user_id: str, key: UUID) -> Turn | None:
    return session.scalar(select(Turn).where(Turn.user_id == user_id, Turn.request_key == key))


def by_id(session: Session, turn_ids: Collection[int | None]) -> dict[int, Turn]:
    return {turn.id: turn for turn in session.scalars(select(Turn).where(Turn.id.in_(turn_ids)))}


def retry_until(turn: Turn) -> datetime | None:
    if turn.status != "failed":
        return None
    return turn.received_at + timedelta(hours=LIMITS.turn_retry_window_hours)


def retry(session: Session, user_id: str, key: UUID, now: datetime) -> bool:
    turn = session.scalar(
        select(Turn).where(Turn.user_id == user_id, Turn.request_key == key).with_for_update()
    )
    until = retry_until(turn) if turn else None
    if turn is None or until is None:
        return False
    if now > until:
        raise RetryExpired
    is_next = _count_open(session, user_id) == 0
    turn.status, turn.tries = "queued", 0
    turn.error_code = turn.finished_at = None
    turn.queued_at = func.clock_timestamp()
    return is_next


def someone_waits(session: Session, user_id: str) -> bool:
    return session.execute(
        text("SELECT EXISTS (SELECT 1 FROM turns WHERE user_id = :u AND status = 'queued')"), {"u": user_id}
    ).scalar_one()


def claim(session: Session, user_id: str) -> ClaimedTurn | None:
    row = session.execute(
        text(
            "UPDATE turns SET status = 'running', attempt = attempt + 1, tries = tries + 1,"
            " lease_until = clock_timestamp() + make_interval(secs => :lease)"
            " FROM chat_messages m"
            " WHERE m.turn_id = turns.id AND m.role = 'user' AND turns.id = ("
            "  SELECT t.id FROM turns t"
            "  JOIN users u ON u.id = t.user_id AND u.privacy_notice_version >= :notice"
            "  WHERE t.user_id = :u AND t.status = 'queued'"
            "  AND NOT EXISTS (SELECT 1 FROM turns r WHERE r.user_id = t.user_id AND r.status = 'running')"
            "  ORDER BY t.id LIMIT 1 FOR UPDATE OF t)"
            " RETURNING turns.id, turns.attempt, turns.tries, turns.user_id, turns.received_at, m.content,"
            " turns.question_id"
        ),
        {"lease": LIMITS.turn_lease_seconds, "notice": PRIVACY_NOTICE_VERSION, "u": user_id},
    ).one_or_none()
    return None if row is None else ClaimedTurn(*row)


def take_back_expired(session: Session, user_id: str | None = None) -> None:
    taken_back = session.execute(
        text(
            "UPDATE turns SET lease_until = NULL,"
            " status = CASE WHEN tries < :most THEN 'queued' ELSE 'failed' END,"
            " error_code = CASE WHEN tries < :most THEN NULL ELSE 'gave_up' END,"
            " finished_at = CASE WHEN tries < :most THEN NULL ELSE clock_timestamp() END"
            " WHERE status = 'running' AND lease_until < clock_timestamp()"
            " AND user_id = coalesce(:u, user_id)"
            " RETURNING id, attempt, status"
        ),
        {"most": LIMITS.turn_max_tries, "u": user_id},
    ).all()
    for turn_id, attempt, status in taken_back:
        fields = {"turn_id": turn_id, "attempt": attempt, "status": status}
        logger.warning("turn_lease_expired", extra={"fields": fields})


def account_nobody_serves(session: Session) -> str | None:
    return session.execute(
        text(
            "SELECT t.user_id FROM turns t"
            " JOIN users u ON u.id = t.user_id AND u.privacy_notice_version >= :notice"
            " WHERE t.status = 'queued' AND t.queued_at < clock_timestamp() - make_interval(secs => :patience)"
            " AND NOT EXISTS (SELECT 1 FROM turns r WHERE r.user_id = t.user_id AND r.status = 'running')"
            " ORDER BY t.queued_at, t.id LIMIT 1"
        ),
        {"notice": PRIVACY_NOTICE_VERSION, "patience": LIMITS.turn_orphan_seconds},
    ).scalar_one_or_none()


def _change_mine(session: Session, turn: ClaimedTurn, **changes: Any) -> None:
    mine = session.scalar(
        update(Turn)
        .where(Turn.id == turn.id, Turn.attempt == turn.attempt, Turn.status == "running")
        .values(**changes)
        .returning(Turn.id)
    )
    if mine is None:
        raise TurnLost


def count_ai_call(session: Session, turn: ClaimedTurn) -> None:
    lease = func.make_interval(0, 0, 0, 0, 0, 0, LIMITS.turn_lease_seconds)
    _change_mine(session, turn, ai_calls=Turn.ai_calls + 1, lease_until=func.clock_timestamp() + lease)


def finish(session: Session, turn: ClaimedTurn, done: TurnResult) -> None:
    _change_mine(
        session,
        turn,
        status="done",
        lease_until=None,
        finished_at=func.clock_timestamp(),
        result={"stored": done.stored.to_dict(), "stop_reason": done.stop_reason, "trace_ids": done.trace_ids},
    )
    session.execute(
        text(
            "INSERT INTO chat_messages (user_id, role, content, question_id, turn_id, created_at)"
            " SELECT user_id, 'assistant', :reply, :question_id, turn_id, created_at"
            " FROM chat_messages WHERE turn_id = :turn_id AND role = 'user'"
        ),
        {
            "reply": done.reply,
            "question_id": done.pending_question.question_id if done.pending_question else None,
            "turn_id": turn.id,
        },
    )


def requeue(session: Session, turn: ClaimedTurn) -> None:
    _change_mine(session, turn, status="queued", lease_until=None)


def fail(session: Session, turn: ClaimedTurn, error_code: str) -> None:
    _change_mine(
        session,
        turn,
        status="failed",
        lease_until=None,
        finished_at=func.clock_timestamp(),
        error_code=error_code,
    )
