from __future__ import annotations

import json
import time

from tests.helpers import csrf_headers


def legacy_payload() -> dict:
    return {
        "source_url": "https://www.youtube.com/watch?v=test-live&token=secret",
        "stream_key": "abcdefghij",
        "authorized": True,
    }


def two_destination_payload() -> dict:
    return {
        "source_url": "https://www.youtube.com/watch?v=test-live",
        "authorized": True,
        "destinations": [
            {"platform": "youtube", "stream_key": "abcdefghij"},
            {
                "platform": "tiktok",
                "stream_key": "tiktokkey",
                "server_url": "rtmp://push.example.com/live",
            },
        ],
    }


def test_legacy_start_status_and_stop(auth_client) -> None:
    response = auth_client.post("/api/start", json=legacy_payload(), headers=csrf_headers(auth_client))
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True
    assert response.json()["state"] in {"VALIDATING", "STARTING", "RUNNING"}

    time.sleep(0.05)
    status = auth_client.get("/api/status")
    assert status.status_code == 200
    body = status.json()
    assert body["state"] == "RUNNING"
    assert body["phase"] == "streaming"
    assert body["source_url"] == "https://www.youtube.com/"
    assert len(body["destinations"]) == 1
    assert body["destinations"][0]["platform"] == "youtube"
    assert "abcdefghij" not in status.text

    stop = auth_client.post("/api/stop", json={}, headers=csrf_headers(auth_client))
    assert stop.status_code == 200
    assert stop.json()["ok"] is True
    time.sleep(0.05)
    assert auth_client.get("/api/status").json()["state"] == "STOPPED"


def test_start_requires_authorized(auth_client) -> None:
    payload = legacy_payload()
    payload["authorized"] = False
    response = auth_client.post("/api/start", json=payload, headers=csrf_headers(auth_client))
    assert response.status_code == 400


def test_start_two_destinations(auth_client) -> None:
    response = auth_client.post(
        "/api/start",
        json=two_destination_payload(),
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 200, response.text
    time.sleep(0.05)
    status = auth_client.get("/api/status").json()
    assert {item["platform"] for item in status["destinations"]} == {"youtube", "tiktok"}
    assert "tiktokkey" not in json.dumps(status, ensure_ascii=False)
    auth_client.post("/api/stop", json={}, headers=csrf_headers(auth_client))


def test_per_destination_stop_and_start(auth_client) -> None:
    response = auth_client.post(
        "/api/start",
        json=two_destination_payload(),
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 200, response.text
    time.sleep(0.05)

    stop = auth_client.post(
        "/api/destinations/tiktok/stop",
        json={},
        headers=csrf_headers(auth_client),
    )
    assert stop.status_code == 200, stop.text
    time.sleep(0.05)
    statuses = {item["platform"]: item["status"] for item in auth_client.get("/api/status").json()["destinations"]}
    assert statuses["tiktok"] == "stopped"
    assert statuses["youtube"] == "running"

    start = auth_client.post(
        "/api/destinations/tiktok/start",
        json={},
        headers=csrf_headers(auth_client),
    )
    assert start.status_code == 200, start.text
    time.sleep(0.05)
    statuses = {item["platform"]: item["status"] for item in auth_client.get("/api/status").json()["destinations"]}
    assert statuses["tiktok"] == "running"
    assert statuses["youtube"] == "running"
    auth_client.post("/api/stop", json={}, headers=csrf_headers(auth_client))


def test_status_has_legacy_fields(auth_client) -> None:
    body = auth_client.get("/api/status").json()
    for key in (
        "state",
        "phase",
        "session_id",
        "source_url",
        "elapsed_media",
        "bitrate",
        "speed",
        "total_size",
        "video",
        "audio",
        "logs",
        "destination_logs",
        "destinations",
        "source",
        "engine_pid",
    ):
        assert key in body
    assert body["phase"] == "idle"
    assert body["state"] == "IDLE"


def test_inspect_source(auth_client, fake_resolver) -> None:
    response = auth_client.post(
        "/api/sources/inspect",
        json={"url": "https://www.youtube.com/watch?v=test-live"},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["source"]["platform"] == "youtube"
    assert body["source"]["title"] == "ToolNet Test Live"
    assert body["source"]["resolution"] == "1920×1080"
    assert fake_resolver.inspect_calls == ["https://www.youtube.com/watch?v=test-live"]


def test_inspect_requires_auth(client) -> None:
    response = client.post(
        "/api/sources/inspect",
        json={"url": "https://www.youtube.com/watch?v=test-live"},
        headers={"Origin": "http://testserver"},
    )
    assert response.status_code == 401


def test_destination_validate_youtube(auth_client, fake_destination_adapters) -> None:
    response = auth_client.post(
        "/api/destinations/validate",
        json={"platform": "youtube", "stream_key": "abcdefghij"},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["reachable"] is True
    assert "abcdefghij" not in response.text
    assert len(fake_destination_adapters["youtube"].dry_runs) == 1


def test_destination_validate_unreachable(auth_client, fake_destination_adapters) -> None:
    fake_destination_adapters["youtube"].reachable = False
    response = auth_client.post(
        "/api/destinations/validate",
        json={"platform": "youtube", "stream_key": "abcdefghij"},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 200
    assert response.json()["ok"] is False


def test_destination_validate_tiktok_requires_server(auth_client) -> None:
    response = auth_client.post(
        "/api/destinations/validate",
        json={"platform": "tiktok", "stream_key": "tiktokkey"},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 422
    assert "Server URL" in response.json()["detail"]


def test_sessions_history_is_sanitized(auth_client) -> None:
    empty = auth_client.get("/api/sessions")
    assert empty.status_code == 200
    assert empty.json()["sessions"] == []

    auth_client.post("/api/start", json=legacy_payload(), headers=csrf_headers(auth_client))
    time.sleep(0.05)
    response = auth_client.get("/api/sessions")
    assert response.status_code == 200
    sessions = response.json()["sessions"]
    assert len(sessions) == 1
    assert sessions[0]["source_url"] == "https://www.youtube.com/"
    assert "abcdefghij" not in response.text
    auth_client.post("/api/stop", json={}, headers=csrf_headers(auth_client))
