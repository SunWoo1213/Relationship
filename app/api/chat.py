from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_providers, get_received_at, get_turn_pool, turn_reader, turn_user
from app.api.schemas import AnswerIn, ChatHistoryItemOut, ChatIn, ChatOut, ChatPendingQuestionOut, TurnOut
from app.auth.deps import current_user
from app.chat import turns, work
from app.chat.history import HISTORY_DEFAULT_LIMIT, HISTORY_MAX_LIMIT, chat_session_id, recent
from app.db.models import ChatMessage, PendingQuestion, Turn, User
from app.db.session import RequestSession, get_sessions
from app.outside import Sessions
from app.settings import LIMITS
from app.tools.questions import question_status
from app.turns import TurnPool

NO_RESULT: dict[str, Any] = {"stored": None, "stop_reason": None, "trace_ids": []}

router = APIRouter()


def _uuid(raw: str) -> UUID | None:
    try:
        key = UUID(raw)
    except ValueError:
        return None
    return key if str(key) == raw.lower() else None


async def key_from_header(
    idempotency_key: str | None = Header(None), _user: User = Depends(turn_user)
) -> UUID:
    if idempotency_key is None:
        raise HTTPException(400, {"code": "idempotency_key_missing"})
    key = _uuid(idempotency_key)
    if key is None:
        raise HTTPException(400, {"code": "idempotency_key_invalid"})
    return key


async def key_from_path(key: str) -> UUID:
    parsed = _uuid(key)
    if parsed is None:
        raise HTTPException(404, {"code": "not_found"})
    return parsed


def _turn_out(turn: Turn) -> TurnOut:
    return TurnOut.model_validate(
        {
            "key": turn.request_key,
            "status": turn.status,
            "error": turn.error_code,
            "retry_until": turns.retry_until(turn),
        }
    )


def _question_out(session: Session, question_id: int | None) -> ChatPendingQuestionOut | None:
    question = session.get(PendingQuestion, question_id) if question_id else None
    if question is None:
        return None
    status = question_status(question, datetime.now(timezone.utc))
    return ChatPendingQuestionOut.model_validate(
        {
            "question_id": question.id,
            "status": status,
            "kind": question.kind,
            "question": question.question,
            "options": question.options,
        }
    )


def _look(session: Session, user_id: str, key: UUID) -> ChatOut:
    turn = turns.find(session, user_id, key)
    if turn is None:
        raise HTTPException(404, {"code": "not_found"})
    answer = session.scalar(
        select(ChatMessage).where(ChatMessage.turn_id == turn.id, ChatMessage.role == "assistant")
    )
    return ChatOut(
        turn=_turn_out(turn),
        reply=answer.content if answer else None,
        session_id=chat_session_id(user_id),
        pending_question=_question_out(session, answer.question_id) if answer else None,
        **(turn.result or NO_RESULT),
    )


def _is_open(shown: ChatOut) -> bool:
    return shown.turn.status in ("queued", "running")


async def _find_answer(pool: TurnPool, sessions: Sessions, user_id: str, key: UUID) -> ChatOut:
    def look(seated: Sessions) -> ChatOut:
        with seated() as session:
            return _look(session, user_id, key)

    return await pool.run(sessions, look)


async def _answer(
    pool: TurnPool, sessions: Sessions, providers: work.Providers, user_id: str, key: UUID, wait: bool
) -> ChatOut:
    def run_next(seated: Sessions) -> bool:
        return work.run_next(user_id, seated, providers) and work.someone_waits(user_id, seated)

    shown = await _find_answer(pool, sessions, user_id, key)
    try:
        async with asyncio.timeout(LIMITS.turn_answer_wait_seconds):
            while _is_open(shown):
                running = pool.start(sessions, run_next)
                if not wait:
                    break
                await asyncio.wait([asyncio.wrap_future(running)])
                shown = await _find_answer(pool, sessions, user_id, key)
                if _is_open(shown):
                    await asyncio.sleep(LIMITS.turn_poll_seconds)
    except TimeoutError:
        shown = await _find_answer(pool, sessions, user_id, key)
    return shown


def _tell_when_to_look_again(response: Response, shown: ChatOut, status_code: int) -> ChatOut:
    if _is_open(shown):
        response.status_code = status_code
        response.headers["Retry-After"] = "1"
    return shown


async def _accept_and_answer(
    response: Response,
    pool: TurnPool,
    sessions: Sessions,
    providers: work.Providers,
    user_id: str,
    key: UUID,
    accept: Callable[[Session], bool],
) -> ChatOut:
    def accept_seated(seated: Sessions) -> bool:
        with seated() as session:
            return accept(session)

    try:
        is_next = await pool.run(sessions, accept_seated)
    except turns.KeyReused:
        raise HTTPException(422, {"code": "idempotency_key_reused"}) from None
    except turns.TooManyWaiting:
        raise HTTPException(429, {"code": "too_many_waiting"}) from None
    shown = await _answer(pool, sessions, providers, user_id, key, wait=is_next)
    return _tell_when_to_look_again(response, shown, 202)


@router.post("/chat", response_model=ChatOut, responses={202: {"model": ChatOut}})
async def chat(
    body: ChatIn,
    response: Response,
    key: UUID = Depends(key_from_header),
    received_at: datetime = Depends(get_received_at),
    user: User = Depends(turn_user),
    pool: TurnPool = Depends(get_turn_pool),
    sessions: Sessions = Depends(get_sessions),
    providers: work.Providers = Depends(get_providers),
) -> ChatOut:
    def accept(session: Session) -> bool:
        return turns.accept(session, user.id, key, body.utterance, received_at)

    return await _accept_and_answer(response, pool, sessions, providers, user.id, key, accept)


@router.post("/answers/{question_id}", response_model=ChatOut, responses={202: {"model": ChatOut}})
async def submit_answer(
    question_id: int,
    body: AnswerIn,
    response: Response,
    key: UUID = Depends(key_from_header),
    received_at: datetime = Depends(get_received_at),
    user: User = Depends(turn_user),
    pool: TurnPool = Depends(get_turn_pool),
    sessions: Sessions = Depends(get_sessions),
    providers: work.Providers = Depends(get_providers),
) -> ChatOut:
    def accept(session: Session) -> bool:
        return turns.accept_answer(session, user.id, key, question_id, body.answer, received_at)

    return await _accept_and_answer(response, pool, sessions, providers, user.id, key, accept)


@router.get("/chat/turns/{key}", response_model=ChatOut)
async def read_turn(
    response: Response,
    user: User = Depends(turn_reader),
    key: UUID = Depends(key_from_path),
    pool: TurnPool = Depends(get_turn_pool),
    sessions: Sessions = Depends(get_sessions),
) -> ChatOut:
    return _tell_when_to_look_again(response, await _find_answer(pool, sessions, user.id, key), 200)


@router.post("/chat/turns/{key}/retry", response_model=ChatOut, responses={202: {"model": ChatOut}})
async def retry_turn(
    response: Response,
    received_at: datetime = Depends(get_received_at),
    user: User = Depends(turn_user),
    key: UUID = Depends(key_from_path),
    pool: TurnPool = Depends(get_turn_pool),
    sessions: Sessions = Depends(get_sessions),
    providers: work.Providers = Depends(get_providers),
) -> ChatOut:
    def requeue(seated: Sessions) -> bool:
        with seated() as session:
            return turns.retry(session, user.id, key, received_at)

    try:
        is_next = await pool.run(sessions, requeue)
    except turns.RetryExpired:
        raise HTTPException(409, {"code": "retry_expired"}) from None
    shown = await _answer(pool, sessions, providers, user.id, key, wait=is_next)
    return _tell_when_to_look_again(response, shown, 202)


@router.get("/chat/history", response_model=list[ChatHistoryItemOut])
def read_chat_history(
    session: RequestSession,
    limit: int = Query(HISTORY_DEFAULT_LIMIT, ge=1, le=HISTORY_MAX_LIMIT),
    user: User = Depends(current_user),
) -> list[ChatHistoryItemOut]:
    messages = recent(session, user.id, limit)
    turn_of = turns.by_id(session, {m.turn_id for m in messages if m.role == "user"})
    return [
        ChatHistoryItemOut.model_validate(
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "question_id": m.question_id,
                "created_at": m.created_at,
                "turn": _turn_out(turn_of[m.turn_id]) if m.role == "user" and m.turn_id else None,
            }
        )
        for m in messages
    ]
