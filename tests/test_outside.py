from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

from app import outside
from app.outside import TooManyAsks, ask, replay
from app.settings import LOOP_MAX_MENTIONS


class Database:
    def __init__(self) -> None:
        self.open = 0

    @contextmanager
    def sessions(self):
        self.open += 1
        try:
            yield MagicMock()
        finally:
            self.open -= 1


@pytest.fixture
def database():
    return Database()


def replayed(database, body):
    return replay(database.sessions, lambda session, answers: body(answers), lambda session: None)


def test_every_question_is_asked_once_with_the_database_released(database):
    asked = []

    def answer(question):
        asked.append((question, database.open))
        return question * 2

    assert replayed(database, lambda answers: [ask(answers, q, lambda q=q: answer(q)) for q in (1, 2, 1)]) == [2, 4, 2]
    assert asked == [(1, 0), (2, 0)]


def test_the_largest_message_fits_with_room_for_answers_that_went_stale():
    recognise, embed_and_judge_each, new_aliases = 1, 2 * LOOP_MAX_MENTIONS, 1

    assert outside.MAX_ASKS >= recognise + embed_and_judge_each + new_aliases + LOOP_MAX_MENTIONS


def test_a_question_that_keeps_changing_stops_after_the_limit(database):
    calls = []

    def body(answers):
        ask(answers, len(calls), lambda: calls.append(None))

    with pytest.raises(TooManyAsks):
        replayed(database, body)

    assert len(calls) == outside.MAX_ASKS == 20


def test_one_call_that_answers_several_questions_counts_once(database):
    calls = []

    def body(answers):
        for batch in range(outside.MAX_ASKS):
            ask(answers, ("batch", batch), lambda: calls.append(None))
            for name in range(3):
                answers.known.setdefault(("name", batch, name), name)
        return "done"

    assert replayed(database, body) == "done"
    assert len(calls) == outside.MAX_ASKS
