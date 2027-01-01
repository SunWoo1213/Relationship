from __future__ import annotations

from collections.abc import Callable, Hashable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, TypeVar

from sqlalchemy.orm import Session

MAX_ASKS = 20

T = TypeVar("T")
Sessions = Callable[[], AbstractContextManager[Session]]


@dataclass
class Answers:
    known: dict[Hashable, Any] = field(default_factory=dict)
    asked: int = 0


class NeedsAnswer(BaseException):
    def __init__(self, seen: Hashable, call: Callable[[], Any]) -> None:
        self.seen = seen
        self.call = call


class TooManyAsks(Exception):
    pass


def ask(answers: Answers, seen: Hashable, call: Callable[[], T]) -> T:
    if seen not in answers.known:
        raise NeedsAnswer(seen, call)
    return answers.known[seen]


def replay(
    sessions: Sessions,
    body: Callable[[Session, Answers], T],
    before_ask: Callable[[Session], None] = lambda _session: None,
    answers: Answers | None = None,
) -> T:
    answers = answers or Answers()
    while True:
        with sessions() as session:
            try:
                return body(session, answers)
            except NeedsAnswer as raised:
                need = raised
                session.rollback()
                if answers.asked == MAX_ASKS:
                    raise TooManyAsks from None
                before_ask(session)
        answers.asked += 1
        answers.known[need.seen] = need.call()
