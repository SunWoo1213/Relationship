from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.agent.loop import run_turn
from app.agent.propose import FakeProposer
from app.agent.respond import QueryAnswer
from app.db.models import Event, PendingQuestion, Person, PersonAlias, PersonFact, Schedule
from app.er.judge import FakeJudge
from app.settings import user_timezone
from app.tools.questions import QUESTION_TTL, answer_question
from tests.auth_helpers import make_ctx, make_user

NOW = datetime(2026, 9, 25, 3, 0, tzinfo=timezone.utc)
A_WEEK_AGO = NOW - timedelta(days=7)
SAID = "민수랑 점심"


@pytest.fixture
def person(db_session, fake_embedder):
    make_user(db_session)
    minsu = Person(user_id="local", display_name="민수", relation_tag="친구", hierarchy="동")
    db_session.add(minsu)
    db_session.flush()
    db_session.add(PersonAlias(person_id=minsu.id, alias="민수", source="system", embedding=fake_embedder(["민수"])[0]))
    db_session.flush()
    return minsu


def add_meal(db_session, person, when):
    db_session.add(Event(person_id=person.id, type="meal", content="점심", raw_utterance="점심", occurred_at=when))
    db_session.flush()


@pytest.fixture
def process_late(db_session, person, fake_embedder):
    def _run(calls, intent="record", **kwargs):
        ctx = make_ctx(db_session, embedder=fake_embedder, now=lambda: NOW, received_at=A_WEEK_AGO)
        proposer = FakeProposer(table={SAID: calls}, intents={SAID: intent})
        return run_turn(ctx, SAID, proposer=proposer, judge=FakeJudge(table={person.id: 0.95}), **kwargs)

    return _run


MEAL_WITHOUT_A_DATE = {
    "name": "add_event",
    "args": {"person": "민수", "type": "meal", "content": "점심", "occurred_at": None},
}


def test_the_ai_reads_dates_from_when_the_message_was_received(db_session, person, fake_embedder):
    seen = []

    class Proposer(FakeProposer):
        def propose(self, utterance, now):
            seen.append(now)
            return super().propose(utterance, now)

    ctx = make_ctx(db_session, embedder=fake_embedder, now=lambda: NOW, received_at=A_WEEK_AGO)
    run_turn(ctx, SAID, proposer=Proposer(), judge=FakeJudge())

    assert seen == [A_WEEK_AGO]
    assert seen[0].utcoffset() == A_WEEK_AGO.astimezone(user_timezone()).utcoffset()


def test_an_event_without_a_date_happened_when_the_message_was_received(db_session, person, process_late):
    process_late([MEAL_WITHOUT_A_DATE])

    assert [event.occurred_at for event in db_session.query(Event)] == [A_WEEK_AGO]


def test_tomorrow_is_counted_from_when_the_message_was_received(process_late):
    turn = process_late([{"name": "add_schedule", "args": {"person": "민수", "title": "점심", "scheduled_at": None}}])

    assert turn.pending_question.options[:2] == ["9월 19일 저녁 7시", "9월 20일 저녁 7시"]


def test_a_late_message_keeps_the_pattern_built_after_it_was_received(db_session, person, process_late):
    for days in range(1, 5):
        add_meal(db_session, person, NOW - timedelta(days=days))

    process_late([MEAL_WITHOUT_A_DATE])

    (pattern,) = db_session.query(PersonFact).filter_by(person_id=person.id, key="pattern:meal")
    assert "5회" in pattern.value


def test_a_late_question_is_answered_with_what_is_still_ahead(db_session, person, process_late):
    add_meal(db_session, person, A_WEEK_AGO)
    for title, when in (("지난 약속", NOW - timedelta(days=1)), ("남은 약속", NOW + timedelta(days=1))):
        db_session.add(Schedule(person_id=person.id, title=title, scheduled_at=when))
    db_session.flush()
    seen = []

    class Answerer:
        def answer(self, question, card, now):
            seen.append((now, [schedule.title for schedule in card.upcoming_schedules]))
            return QueryAnswer(text="곧 만나요.", tokens_in=0, tokens_out=0, provider="fake", model=None)

    process_late([{"name": "search_person", "args": {"query": "민수"}}], intent="query", answerer=Answerer())

    assert seen == [(A_WEEK_AGO, ["남은 약속"])]


def test_a_chip_pressed_in_time_still_counts_when_it_is_processed_after_the_question_expired(db_session):
    make_user(db_session)
    asked_at = NOW - QUESTION_TTL - timedelta(seconds=10)
    question = PendingQuestion(
        session_id="chat:local", user_id="local", kind="new_person", question="?", options=["네"],
        context={}, created_at=asked_at,
    )
    db_session.add(question)
    db_session.flush()
    pressed_in_time = make_ctx(db_session, now=lambda: NOW, received_at=NOW - timedelta(seconds=20))

    answered = answer_question(pressed_in_time, question.id, "네")

    assert answered.status == "answered"
    assert question.answered_at == NOW
