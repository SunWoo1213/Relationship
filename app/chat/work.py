from __future__ import annotations

import logging
from dataclasses import dataclass, replace

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agent import Proposer, ResumeInput, TurnResult, resume_turn, run_turn
from app.agent.types import LOOP_TRACE_TOOL_NAME, STEP_LOOP_ERROR
from app.ai_log import reason
from app.chat import turns
from app.chat.history import chat_session_id
from app.db.models import AgentTrace, PendingQuestion
from app.db.session import lost_to_contention
from app.embedding import EmbedderCallable, EmbeddingProvider
from app.er import Judge
from app.er.types import JudgeUnavailable
from app.jobs.store import lock_account
from app.observability import note_user
from app.outside import Answers, Sessions, TooManyAsks
from app.outside_ai import TURN_FAILURES, OutsideAi
from app.settings import LIMITS
from app.tools.context import TRACE_MAX_STRING, ToolContext
from app.turns import replay_turn

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Providers:
    proposer: Proposer | None
    judge: Judge | None
    embedder: EmbeddingProvider | EmbedderCallable | None


def trace_failure(session: Session, session_id: str, utterance: str, error: Exception) -> None:
    session.add(AgentTrace(
        session_id=session_id,
        step=STEP_LOOP_ERROR,
        tool_name=LOOP_TRACE_TOOL_NAME,
        input={"utterance": utterance[:TRACE_MAX_STRING]},
        output={"error": type(error).__name__, "message": str(error)[:TRACE_MAX_STRING]},
        tokens_in=0,
        tokens_out=0,
    ))


def load_resume_input(session: Session, question_id: int) -> ResumeInput:
    question = session.get_one(PendingQuestion, question_id)
    context = question.context if isinstance(question.context, dict) else {}
    return ResumeInput(kind=question.kind, context=context, answer=question.answer or "")


def _resume(ctx: ToolContext, question_id: int, ai: OutsideAi) -> TurnResult:
    question = ctx.session.get_one(PendingQuestion, question_id)
    return resume_turn(
        replace(ctx, session_id=question.session_id),
        load_resume_input(ctx.session, question_id),
        question_id=question_id,
        judge=ai,
        answerer=ai,
    )


def _run(turn: turns.ClaimedTurn, sessions: Sessions, providers: Providers) -> None:
    def body(session: Session, answers: Answers) -> None:
        lock_account(session, turn.user_id)
        ai = OutsideAi(answers, providers.proposer, providers.judge, providers.embedder)
        ctx = ToolContext(
            session=session,
            session_id=chat_session_id(turn.user_id),
            user_id=turn.user_id,
            embedder=ai.embed if providers.embedder else None,
            received_at=turn.received_at,
        )
        if turn.question_id is None:
            done = run_turn(ctx, turn.utterance, proposer=ai, judge=ai, answerer=ai)
        else:
            done = _resume(ctx, turn.question_id, ai)
        turns.finish(session, turn, done)

    replay_turn(sessions, body, lambda session: turns.count_ai_call(session, turn))


def _error_code(error: Exception) -> str:
    if isinstance(error, JudgeUnavailable):
        return "ai_unavailable"
    if isinstance(error, TURN_FAILURES):
        return "turn_failed"
    if isinstance(error, TooManyAsks) or lost_to_contention(error):
        return "busy"
    return "internal_error"


def _record_failure(turn: turns.ClaimedTurn, sessions: Sessions, error: Exception) -> None:
    fields = {"step": "turn", "turn_id": turn.id, "attempt": turn.attempt, **reason(error)}
    logger.warning("step_failed", exc_info=error, extra={"fields": fields})
    with sessions() as session:
        if lost_to_contention(error) and turn.tries < LIMITS.turn_max_tries:
            turns.requeue(session, turn)
            return
        turns.fail(session, turn, _error_code(error))
        if isinstance(error, TURN_FAILURES):
            trace_failure(session, chat_session_id(turn.user_id), turn.utterance, error)


def run(turn: turns.ClaimedTurn, sessions: Sessions, providers: Providers) -> None:
    try:
        try:
            _run(turn, sessions, providers)
        except turns.TurnLost:
            raise
        except Exception as error:
            _record_failure(turn, sessions, error)
    except turns.TurnLost:
        logger.warning("turn_lost", extra={"fields": {"turn_id": turn.id, "attempt": turn.attempt}})


def _claim(user_id: str, sessions: Sessions) -> turns.ClaimedTurn | None:
    try:
        with sessions() as session:
            turns.take_back_expired(session, user_id)
            return turns.claim(session, user_id)
    except IntegrityError:
        return None


def claim_abandoned(sessions: Sessions) -> turns.ClaimedTurn | None:
    with sessions() as session:
        user_id = turns.account_nobody_serves(session)
    return _claim(user_id, sessions) if user_id else None


def run_next(user_id: str, sessions: Sessions, providers: Providers) -> bool:
    turn = _claim(user_id, sessions)
    if turn is None:
        return False
    note_user(user_id)
    run(turn, sessions, providers)
    return True


def someone_waits(user_id: str, sessions: Sessions) -> bool:
    with sessions() as session:
        return turns.someone_waits(session, user_id)
