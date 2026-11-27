from __future__ import annotations

import json

from app.repositories.session_repository import SessionRepository


def test_repository_lifecycle_and_no_keys(tmp_path) -> None:
    repository = SessionRepository(tmp_path / "sessions.db")
    repository.init()
    repository.create(
        "session-1",
        "https://www.youtube.com/",
        "youtube",
        "Test Live",
        ["youtube", "tiktok"],
    )
    row = repository.get("session-1")
    assert row is not None
    assert row["state"] == "VALIDATING"
    assert row["destinations"] == ["youtube", "tiktok"]
    assert "stream_key" not in row

    repository.update_state("session-1", "RUNNING")
    assert repository.get("session-1")["state"] == "RUNNING"

    repository.finish("session-1", "COMPLETED", "ok")
    row = repository.get("session-1")
    assert row["state"] == "COMPLETED"
    assert row["error"] == "ok"
    assert row["finished_at"] is not None

    recent = repository.list_recent()
    assert len(recent) == 1
    assert "secret-key-value" not in json.dumps(recent)


def test_repository_list_recent_limit(tmp_path) -> None:
    repository = SessionRepository(tmp_path / "sessions.db")
    repository.init()
    for index in range(3):
        repository.create(f"session-{index}", "https://x.com/", "twitter", f"Live {index}", ["youtube"])
    assert len(repository.list_recent(2)) == 2
    assert len(repository.list_recent(0)) == 1
