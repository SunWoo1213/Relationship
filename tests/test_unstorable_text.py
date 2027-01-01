from __future__ import annotations

import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_embedder, get_proposer, get_session
from app.api.schemas import ChatIn
from app.main import create_app
from tests.auth_helpers import logged_in_client
from tests.chat_client import send

NUL = "민수\x00랑 저녁"
LONE_SURROGATE = "민수\ud800랑 저녁"
KEYS = {"p256dh": "AAAA", "auth": "BBBB"}
SIGNUP = {"username": "sunny_99", "nickname": "해", "password": "password123", "privacy_notice_accepted": True}


@pytest.fixture
def client(db_session) -> TestClient:
    class NeverCalled:
        def propose(self, utterance, now):
            raise AssertionError("the AI was asked about text that cannot be stored")

    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_embedder] = lambda: None
    app.dependency_overrides[get_proposer] = NeverCalled
    client = logged_in_client(app, db_session)
    client._transport.raise_server_exceptions = False
    return client


@pytest.mark.parametrize("bad", [NUL, LONE_SURROGATE], ids=["nul", "surrogate"])
@pytest.mark.parametrize(
    ("path", "body", "status"),
    [
        ("/chat", lambda bad: {"utterance": bad}, 422),
        ("/push/subscriptions", lambda bad: {"endpoint": f"https://push.example/{bad}", "keys": KEYS}, 422),
        ("/answers/1", lambda bad: {"answer": bad}, 404),
        ("/auth/logout", lambda bad: {"endpoint": f"https://push.example/{bad}"}, 204),
        ("/auth/signup", lambda bad: SIGNUP | {"username": bad}, 422),
        ("/auth/signup", lambda bad: SIGNUP | {"nickname": bad}, 422),
        ("/auth/login", lambda bad: {"username": bad, "password": "password123"}, 401),
    ],
    ids=["chat", "push", "answer", "logout", "signup-username", "signup-nickname", "login"],
)
def test_text_the_database_cannot_store_never_becomes_a_server_error(client, path, body, status, bad):
    content = json.dumps(body(bad))

    headers = {"Content-Type": "application/json", "Idempotency-Key": str(uuid.uuid4())}
    resp = client.post(path, content=content, headers=headers)

    assert resp.status_code == status


def test_a_refused_request_does_not_repeat_what_was_sent(client):
    resp = send(client, NUL)

    assert resp.status_code == 422
    assert "저녁" not in resp.text


def test_line_breaks_tabs_and_emoji_are_still_accepted():
    text = "민수랑\n저녁\t먹음 👨‍👩‍👧"

    assert ChatIn(utterance=text).utterance == text
