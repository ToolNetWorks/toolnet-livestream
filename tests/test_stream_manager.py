from __future__ import annotations

import asyncio
import json

import pytest

from app.core.exceptions import BusyError, SourceError
from app.core.redaction import Redactor
from app.core.schemas import DestinationInput, StartPayload
from app.services.stream_manager import StreamManager
from tests.fakes import (
    FakeEngine,
    FakeMonitor,
    FakeRepository,
    FakeResolver,
    make_destination_adapters,
)
from tests.helpers import wait_for_state


def make_manager(
    settings,
    *,
    engine: FakeEngine | None = None,
    resolver: FakeResolver | None = None,
    repository: FakeRepository | None = None,
    adapters=None,
) -> StreamManager:
    return StreamManager(
        settings,
        resolver or FakeResolver(),
        engine or FakeEngine(),
        repository or FakeRepository(),
        FakeMonitor(),
        Redactor(),
        adapters or make_destination_adapters(),
    )


def payload(*, youtube_key: str = "abcdefghij", tiktok_key: str = "tiktokkey") -> StartPayload:
    return StartPayload(
        source_url="https://www.youtube.com/watch?v=test-live&token=secret",
        authorized=True,
        destinations=[
            DestinationInput(platform="youtube", stream_key=youtube_key),
            DestinationInput(
                platform="tiktok",
                stream_key=tiktok_key,
                server_url="rtmp://push.example.com/live",
            ),
        ],
    )


async def test_start_two_destinations_status_and_shutdown(settings) -> None:
    engine = FakeEngine(hold=True)
    repository = FakeRepository()
    manager = make_manager(settings, engine=engine, repository=repository)
    result = await manager.start(payload())
    assert result["ok"] is True
    assert result["state"] == "VALIDATING"
    await asyncio.wait_for(engine.started.wait(), timeout=2)

    status = await wait_for_state(manager, "RUNNING")
    assert status["state"] == "RUNNING"
    assert status["phase"] == "streaming"
    assert status["engine_pid"] == 4242
    assert status["elapsed_media"] == "00:00:03"
    assert status["bitrate"] == "2500.0kbits/s"
    assert status["speed"] == "1.0x"
    assert status["total_size"] == "1.0 MB"
    assert status["engine_fps"] == "30"
    assert status["video"] == "H264 · 1920×1080"
    assert status["audio"] == "AAC"
    assert status["source"]["platform"] == "youtube"
    assert status["source_url"] == "https://www.youtube.com/"
    assert len(status["destinations"]) == 2
    assert {item["platform"] for item in status["destinations"]} == {"youtube", "tiktok"}
    assert all(item["status"] == "running" for item in status["destinations"])
    assert "abcdefghij" not in json.dumps(status, ensure_ascii=False)
    assert "tiktokkey" not in json.dumps(status, ensure_ascii=False)

    assert len(engine.calls) == 2
    assert all(len(call["destinations"]) == 1 for call in engine.calls)
    assert {call["destinations"][0].platform for call in engine.calls} == {"youtube", "tiktok"}
    assert repository.created[0]["source_url"] == "https://www.youtube.com/"
    assert repository.created[0]["destinations"] == ["youtube", "tiktok"]
    assert "abcdefghij" not in json.dumps(repository.created, ensure_ascii=False)

    await manager.shutdown()
    final = manager.status()
    assert final["state"] == "STOPPED"
    assert all(item["status"] == "stopped" for item in final["destinations"])
    assert repository.finished[-1][1] == "STOPPED"


async def test_busy_start_is_rejected(settings) -> None:
    engine = FakeEngine(hold=True)
    manager = make_manager(settings, engine=engine)
    await manager.start(payload())
    with pytest.raises(BusyError):
        await manager.start(payload())
    await manager.shutdown()


async def test_source_error_sets_error_without_engine(settings) -> None:
    engine = FakeEngine(hold=True)
    resolver = FakeResolver(error=SourceError("Nguồn đã kết thúc."))
    repository = FakeRepository()
    manager = make_manager(settings, engine=engine, resolver=resolver, repository=repository)
    await manager.start(payload())
    status = await wait_for_state(manager, "ERROR")
    assert "Nguồn đã kết thúc." in status["error"]
    assert engine.calls == []
    assert all(item["status"] == "error" for item in status["destinations"])
    assert repository.finished[-1][1] == "ERROR"


async def test_engine_exit_error_sets_error(settings) -> None:
    engine = FakeEngine(exit_code=1)
    manager = make_manager(settings, engine=engine)
    await manager.start(payload())
    status = await wait_for_state(manager, "ERROR")
    assert "FFmpeg thoát với mã 1" in status["error"]
    assert all(item["status"] == "error" for item in status["destinations"])


async def test_partial_destination_error_completes(settings) -> None:
    engine = FakeEngine(exit_code=0, destination_errors={"youtube": "YouTube từ chối kết nối."})
    manager = make_manager(settings, engine=engine)
    await manager.start(payload())
    status = await wait_for_state(manager, "COMPLETED")
    assert "Một số đầu ra lỗi" in status["error"]
    youtube = next(item for item in status["destinations"] if item["platform"] == "youtube")
    tiktok = next(item for item in status["destinations"] if item["platform"] == "tiktok")
    assert youtube["status"] == "error"
    assert "YouTube từ chối" in youtube["error"]
    assert tiktok["status"] == "completed"


async def test_all_destination_errors_set_error(settings) -> None:
    engine = FakeEngine(
        exit_code=0,
        destination_errors={"youtube": "YouTube lỗi.", "tiktok": "TikTok lỗi."},
    )
    manager = make_manager(settings, engine=engine)
    await manager.start(payload())
    status = await wait_for_state(manager, "ERROR")
    assert "Tất cả đầu ra" in status["error"]


async def test_stop_during_inspect_cancels_task(settings) -> None:
    resolver = FakeResolver(hold_inspect=True)
    engine = FakeEngine(hold=True)
    manager = make_manager(settings, engine=engine, resolver=resolver)
    await manager.start(payload())
    await asyncio.wait_for(resolver.inspect_started.wait(), timeout=2)
    assert await manager.stop() is True
    status = await wait_for_state(manager, "STOPPED")
    assert status["engine_pid"] is None
    assert engine.calls == []


async def test_stop_idle_returns_false(settings) -> None:
    manager = make_manager(settings)
    assert await manager.stop() is False


async def test_no_auto_restart(settings) -> None:
    engine = FakeEngine(exit_code=0)
    manager = make_manager(settings, engine=engine)
    await manager.start(payload())
    status = await wait_for_state(manager, "COMPLETED")
    await asyncio.sleep(0.05)
    assert len(engine.calls) == 2
    assert manager.status()["state"] == "COMPLETED"
    assert await manager.stop() is False
    assert status["error"] == ""


async def test_failure_redacts_stream_key(settings) -> None:
    engine = FakeEngine(run_error=SourceError("Nguồn lỗi với key abcdefghij"))
    manager = make_manager(settings, engine=engine)
    await manager.start(payload())
    status = await wait_for_state(manager, "ERROR")
    assert "abcdefghij" not in json.dumps(status, ensure_ascii=False)
    assert "[ĐÃ ẨN]" in status["error"]


async def test_stop_and_restart_single_destination(settings) -> None:
    engine = FakeEngine(hold=True)
    manager = make_manager(settings, engine=engine)
    await manager.start(payload())
    status = await wait_for_state(manager, "RUNNING")
    assert all(item["status"] == "running" for item in status["destinations"])

    assert await manager.stop("tiktok") is True
    for _ in range(200):
        statuses = {item["platform"]: item["status"] for item in manager.status()["destinations"]}
        if statuses.get("tiktok") == "stopped":
            break
        await asyncio.sleep(0.01)
    statuses = {item["platform"]: item["status"] for item in manager.status()["destinations"]}
    assert statuses["tiktok"] == "stopped"
    assert statuses["youtube"] == "running"

    await manager.start_destination("tiktok")
    for _ in range(200):
        statuses = {item["platform"]: item["status"] for item in manager.status()["destinations"]}
        if statuses.get("tiktok") == "running":
            break
        await asyncio.sleep(0.01)
    statuses = {item["platform"]: item["status"] for item in manager.status()["destinations"]}
    assert statuses["tiktok"] == "running"
    assert statuses["youtube"] == "running"
    await manager.shutdown()


async def test_unknown_destination_stop_returns_false(settings) -> None:
    manager = make_manager(settings)
    assert await manager.stop("unknown") is False


async def test_repository_states_are_recorded(settings) -> None:
    engine = FakeEngine(hold=True)
    repository = FakeRepository()
    manager = make_manager(settings, engine=engine, repository=repository)
    await manager.start(payload())
    await asyncio.wait_for(engine.started.wait(), timeout=2)
    await wait_for_state(manager, "RUNNING")
    await manager.shutdown()
    assert repository.created[0]["state"] == "VALIDATING"
    states = [state for _session_id, state, _error in repository.states]
    assert "STARTING" in states
    assert "RUNNING" in states
    assert "STOPPING" in states
    assert "STOPPED" in states
