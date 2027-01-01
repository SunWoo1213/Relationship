from __future__ import annotations

from collections.abc import Callable, Hashable
from contextlib import AbstractContextManager
from typing import Any, TypeVar

from sqlalchemy.orm import Session

MAX_ASKS = 12

T = TypeVar("T")
Sessions = Callable[[], AbstractContextManager[Session]]
Answers = dict[Hashable, Any]


class NeedsAnswer(BaseException):
    def __init__(self, seen: Hashable, call: Callable[[], Any]) -> None:
        self.seen = seen
        self.call = call


class TooManyAsks(Exception):
    pass


def ask(answers: Answers, seen: Hashable, call: Callable[[], T]) -> T:
    if seen not in answers:
        raise NeedsAnswer(seen, call)
    return answers[seen]


def replay(
    sessions: Sessions, body: Callable[[Session, Answers], T], before_ask: Callable[[Session], None]
) -> T:
    answers: Answers = {}
    while True:
        with sessions() as session:
            try:
                return body(session, answers)
            except NeedsAnswer as raised:
                need = raised
                session.rollback()
                if len(answers) == MAX_ASKS:
                    raise TooManyAsks from None
                before_ask(session)
        answers[need.seen] = need.call()
