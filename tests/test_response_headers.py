from __future__ import annotations

import pytest
from fastapi import Response
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client() -> TestClient:
    app = create_app()

    @app.get("/_boom")
    def _boom() -> None:
        raise RuntimeError("boom")

    @app.get("/_own")
    def _own(response: Response) -> None:
        response.headers["Cache-Control"] = "no-cache"

    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(
    ("path", "status"), [("/openapi.json", 200), ("/persons", 401), ("/no-such-path", 404), ("/_boom", 500)]
)
def test_api_responses_forbid_storing_them(client, path, status):
    resp = client.get(path)

    assert resp.status_code == status
    assert resp.headers["Cache-Control"] == "no-store"


def test_a_cache_header_the_route_chose_is_kept(client):
    assert client.get("/_own").headers["Cache-Control"] == "no-cache"
