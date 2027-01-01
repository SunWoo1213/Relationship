from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.agent.propose import FakeProposer
from app.api.deps import get_embedder, get_judge, get_proposer, get_session
from app.db.models import Event, PendingQuestion, Person, PersonAlias
from app.er.types import Judgement
from app.main import create_app
from tests.auth_helpers import logged_in_client
from tests.chat_client import send

pytestmark = pytest.mark.dbtest

USER = "same-name-user"
SEOUL = ZoneInfo("Asia/Seoul")
THIS_YEAR = datetime.now(SEOUL).year
REJECT = "아니요, 다른 사람이에요"
FRIEND = ("친구", "동")


class _UnsureJudge:
    def judge(self, mention, utterance, passed):
        return Judgement(matched_person_id=passed[0].person_id, s_llm=0.55, reason="unsure")


def _dinner(mention: str) -> list[dict]:
    return [
        {
            "name": "add_event",
            "args": {
                "person": mention,
                "type": "meal",
                "content": "저녁",
                "occurred_at": f"{THIS_YEAR}-02-03T19:00:00+09:00",
            },
        }
    ]


@pytest.fixture()
def client(db_session):
    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_embedder] = lambda: None
    app.dependency_overrides[get_judge] = _UnsureJudge
    app.dependency_overrides[get_proposer] = lambda: FakeProposer(
        table={
            "민수랑 저녁": _dinner("민수"),
            "형이랑 저녁": _dinner("형"),
            "민수 어떤 사람이야?": [{"name": "search_person", "args": {"query": "민수"}}],
        },
        intents={"민수 어떤 사람이야?": "query"},
    )
    return logged_in_client(app, db_session, USER)


@pytest.fixture()
def save(db_session):
    def _save(name, relation, hierarchy, *events, aliases=("민수",)) -> int:
        person = Person(
            user_id=USER, display_name=name, relation_tag=relation, hierarchy=hierarchy
        )
        db_session.add(person)
        db_session.flush()
        for alias in aliases:
            db_session.add(PersonAlias(person_id=person.id, alias=alias, source="user_said"))
        for year, month, day, event_type, sensitive in events:
            db_session.add(
                Event(
                    person_id=person.id,
                    type=event_type,
                    content="비밀 내용",
                    raw_utterance="비밀 원문",
                    occurred_at=datetime(year, month, day, 12, tzinfo=SEOUL),
                    sensitive_category=sensitive,
                )
            )
        db_session.flush()
        return person.id

    return _save


def _say(client, utterance: str) -> dict:
    resp = send(client, utterance)
    assert resp.status_code == 200
    question = resp.json()["pending_question"]
    assert question is not None, resp.json()["reply"]
    return question


def _answer(client, question: dict, answer: str) -> dict:
    resp = client.post(f"/answers/{question['question_id']}", json={"answer": answer})
    assert resp.status_code == 200
    return resp.json()


def _person_by_option(db_session, question: dict) -> dict[str, int]:
    return db_session.get(PendingQuestion, question["question_id"]).context["candidate_ids"]


def test_second_same_name_person_can_still_be_recorded(client, db_session):
    first = _say(client, "민수랑 저녁")
    _answer(client, first, "친구로 기억할게요")
    second = _say(client, "민수랑 저녁")
    relation = _answer(client, second, REJECT)["pending_question"]
    _answer(client, relation, "직장으로 기억할게요")

    question = _say(client, "민수랑 저녁")
    assert question["options"] == ["민수 (친구)", "민수 (직장)", REJECT]
    assert _answer(client, question, "민수 (직장)")["stored"]["events"] == 1

    owners = db_session.execute(
        select(Person.relation_tag)
        .join(Event, Event.person_id == Person.id)
        .where(Person.user_id == USER)
        .order_by(Event.id)
    )
    assert list(owners.scalars()) == ["친구", "직장", "직장"]


def test_last_event_tells_same_relation_people_apart(client, save):
    save("민수", *FRIEND, (THIS_YEAR, 1, 3, "meal", None), (THIS_YEAR, 1, 5, "other", None))
    save("민수", *FRIEND, (THIS_YEAR - 1, 12, 28, "personal_share", None))
    options = _say(client, "민수랑 저녁")["options"]
    assert options == [
        "민수 (친구 · 1월 5일 기타)",
        f"민수 (친구 · {THIS_YEAR - 1}년 12월 28일 개인 이야기)",
        REJECT,
    ]


def test_sensitive_event_is_not_shown_in_options(client, save):
    save("민수", *FRIEND, (THIS_YEAR, 1, 3, "meal", None), (THIS_YEAR, 1, 5, "conflict", "health"))
    save("민수", *FRIEND, (THIS_YEAR, 1, 6, "conflict", "health"))
    options = _say(client, "민수랑 저녁")["options"]
    assert options == ["민수 (친구 · 1월 3일 식사)", "민수 (친구 · 2번째로 저장)", REJECT]


def test_saved_order_counts_only_same_name_people(client, save):
    save("민수 선배", *FRIEND)
    save("민수", *FRIEND)
    save("민수", *FRIEND)
    options = _say(client, "민수랑 저녁")["options"]
    assert options == ["민수 선배", "민수 (친구 · 1번째로 저장)", "민수 (친구 · 2번째로 저장)", REJECT]


def test_saved_order_means_the_same_person_in_every_question(client, db_session, save):
    save("민수", *FRIEND)
    second = save("민수", *FRIEND, aliases=("민수", "형"))
    third = save("민수", *FRIEND, aliases=("민수", "형"))
    for utterance in ("민수랑 저녁", "형이랑 저녁"):
        people = _person_by_option(db_session, _say(client, utterance))
        assert people["민수 (친구 · 2번째로 저장)"] == second
        assert people["민수 (친구 · 3번째로 저장)"] == third


def test_every_same_name_person_can_be_chosen(client, db_session, save):
    others = [save(f"민수 {n}", *FRIEND) for n in range(4)]
    relations = ("친구", "직장", "가족", "지인")
    same_name = [save("민수", relation, "동") for relation in relations]

    question = _say(client, "민수랑 저녁")

    people = _person_by_option(db_session, question)
    assert {f"민수 ({r})": pid for r, pid in zip(relations, same_name, strict=True)}.items() <= (
        people.items()
    )
    assert [pid for pid in people.values() if pid in others] == others[:3]
    _answer(client, question, "민수 (지인)")
    owner = db_session.execute(
        select(Event.person_id).join(Person).where(Person.user_id == USER)
    ).scalar_one()
    assert owner == same_name[-1]


def test_question_with_plain_names_still_reaches_the_chosen_person(client, db_session, save):
    save("김민수", *FRIEND)
    chosen = save("이민수", *FRIEND)
    question = _say(client, "민수랑 저녁")
    assert question["options"] == ["김민수", "이민수", REJECT]
    _answer(client, question, "이민수")
    owner = db_session.execute(
        select(Event.person_id).join(Person).where(Person.user_id == USER)
    ).scalar_one()
    assert owner == chosen


def test_query_question_tells_same_name_people_apart(client, save):
    save("민수", "친구", "동")
    save("민수", "직장", "동")
    question = _say(client, "민수 어떤 사람이야?")
    assert question["options"] == ["민수 (친구)", "민수 (직장)", REJECT]
    assert "직장" in _answer(client, question, "민수 (직장)")["reply"]
