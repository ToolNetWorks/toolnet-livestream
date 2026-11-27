from __future__ import annotations

import os

from tests.helpers import csrf_headers


def test_login_sets_httponly_session_and_readable_csrf(client) -> None:
    response = client.post(
        "/api/login",
        json={"password": os.environ["TOOLNET_ADMIN_PASSWORD"]},
        headers={"Origin": "http://testserver"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["csrf_token"]
    assert client.cookies.get("toolnet_session")
    assert client.cookies.get("toolnet_csrf") == body["csrf_token"]

    cookies = response.headers.get_list("set-cookie")
    session_cookie = next(item for item in cookies if item.startswith("toolnet_session="))
    csrf_cookie = next(item for item in cookies if item.startswith("toolnet_csrf="))
    assert "HttpOnly" in session_cookie
    assert "SameSite=strict" in session_cookie
    assert "HttpOnly" not in csrf_cookie
    assert "SameSite=strict" in csrf_cookie


def test_login_rejects_wrong_password(client) -> None:
    response = client.post(
        "/api/login",
        json={"password": "wrong-password"},
        headers={"Origin": "http://testserver"},
    )
    assert response.status_code == 401
    assert client.cookies.get("toolnet_session") is None


def test_login_rejects_cross_origin(client) -> None:
    response = client.post(
        "/api/login",
        json={"password": os.environ["TOOLNET_ADMIN_PASSWORD"]},
        headers={"Origin": "http://evil.example"},
    )
    assert response.status_code == 403
    assert client.cookies.get("toolnet_session") is None


def test_status_requires_auth(client) -> None:
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/sessions").status_code == 401


def test_post_requires_csrf(auth_client) -> None:
    response = auth_client.post(
        "/api/start",
        json={
            "source_url": "https://www.youtube.com/watch?v=test-live",
            "stream_key": "abcdefghij",
            "authorized": True,
        },
        headers={"Origin": "http://testserver"},
    )
    assert response.status_code == 403
    assert "CSRF" in response.json()["detail"]


def test_post_rejects_missing_csrf_cookie(auth_client) -> None:
    headers = csrf_headers(auth_client)
    auth_client.cookies.delete("toolnet_csrf")
    response = auth_client.post(
        "/api/start",
        json={
            "source_url": "https://www.youtube.com/watch?v=test-live",
            "stream_key": "abcdefghij",
            "authorized": True,
        },
        headers=headers,
    )
    assert response.status_code == 403


def test_logout_invalidates_session(auth_client) -> None:
    response = auth_client.post("/api/logout", json={}, headers=csrf_headers(auth_client))
    assert response.status_code == 200
    assert auth_client.get("/api/status").status_code == 401
