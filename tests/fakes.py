from __future__ import annotations

import asyncio
from dataclasses import dataclass

from app.adapters.destinations.base import DestinationAdapter, DestinationConfig
from app.adapters.sources.base import ResolvedSource, SourceInfo
from app.core.exceptions import DestinationError
from app.services.ffmpeg_engine import EngineResult
from app.services.stream_monitor import EngineMetrics


def make_source_info(
    url: str = "https://www.youtube.com/watch?v=test-live",
    platform: str = "youtube",
    label: str = "YouTube Live / VOD",
) -> SourceInfo:
    return SourceInfo(
        url=url,
        platform=platform,
        platform_label=label,
        title="ToolNet Test Live",
        is_live=True,
        was_live=False,
        width=1920,
        height=1080,
        fps=30.0,
        vcodec="h264",
        acodec="aac",
        duration=None,
    )


class FakeSourceAdapter:
    platform = "youtube"
    platform_label = "YouTube Live / VOD"


class FakeResolver:
    def __init__(
        self,
        info: SourceInfo | None = None,
        resolved: ResolvedSource | None = None,
        error: Exception | None = None,
        hold_inspect: bool = False,
    ) -> None:
        self.info = info or make_source_info()
        self.resolved = resolved or ResolvedSource(
            url="https://cdn.example.com/live/stream.m3u8",
            platform=self.info.platform,
            is_live=True,
            info=self.info,
        )
        self.error = error
        self.hold_inspect = hold_inspect
        self.inspect_started = asyncio.Event()
        self.inspect_release = asyncio.Event()
        self.inspect_calls: list[str] = []
        self.resolve_calls: list[str] = []
        self.adapters = [FakeSourceAdapter()]

    async def inspect(self, url: str) -> SourceInfo:
        self.inspect_calls.append(url)
        self.inspect_started.set()
        if self.hold_inspect:
            await self.inspect_release.wait()
        if self.error:
            raise self.error
        return self.info

    async def resolve(self, url: str, info: SourceInfo | None = None) -> ResolvedSource:
        self.resolve_calls.append(url)
        if self.error:
            raise self.error
        if self.resolved.info is None:
            self.resolved.info = info or self.info
        return self.resolved


class FakeEngine:
    def __init__(
        self,
        *,
        hold: bool = False,
        exit_code: int = 0,
        destination_errors: dict[str, str] | None = None,
        run_error: Exception | None = None,
    ) -> None:
        self.hold = hold
        self.release = asyncio.Event()
        self.exit_code = exit_code
        self.destination_errors = destination_errors or {}
        self.run_error = run_error
        self.started = asyncio.Event()
        self.calls: list[dict] = []
        self.commands: list[list[str]] = []

    def build_command(self, source, destinations, settings) -> list[str]:
        cmd = ["ffmpeg", "-i", source.url]
        for destination in destinations:
            cmd.extend(["-f", "flv", destination.url])
        self.commands.append(cmd)
        return cmd

    async def run(self, source, destinations, settings, callbacks, stop_event):
        self.calls.append(
            {
                "source": source,
                "destinations": list(destinations),
                "settings": settings,
                "callbacks": callbacks,
                "stop_event": stop_event,
            }
        )
        callbacks.on_start(4242)
        callbacks.on_progress(
            {
                "out_time": "00:00:03.000000",
                "bitrate": "2500.0kbits/s",
                "speed": "1.0x",
                "total_size": "1048576",
                "fps": "30",
                "progress": "continue",
            }
        )
        for platform, message in self.destination_errors.items():
            callbacks.on_destination_error(platform, message)
        self.started.set()
        if self.run_error:
            raise self.run_error
        if self.hold:
            stop_task = asyncio.create_task(stop_event.wait())
            release_task = asyncio.create_task(self.release.wait())
            await asyncio.wait({stop_task, release_task}, return_when=asyncio.FIRST_COMPLETED)
            for task in (stop_task, release_task):
                task.cancel()
            await asyncio.gather(stop_task, release_task, return_exceptions=True)
        callbacks.on_exit(self.exit_code)
        return EngineResult(
            exit_code=self.exit_code,
            stopped=stop_event.is_set(),
            destination_errors=dict(self.destination_errors),
            error="" if self.exit_code == 0 else f"FFmpeg thoát với mã {self.exit_code}.",
        )


class FakeRepository:
    def __init__(self) -> None:
        self.created: list[dict] = []
        self.states: list[tuple[str, str, str]] = []
        self.finished: list[tuple[str, str, str]] = []
        self.rows: list[dict] = []

    def init(self) -> None:
        return None

    def create(
        self,
        session_id: str,
        source_url: str,
        source_platform: str,
        source_title: str,
        destinations: list[str],
    ) -> None:
        row = {
            "id": session_id,
            "source_url": source_url,
            "source_platform": source_platform,
            "source_title": source_title,
            "destinations": list(destinations),
            "state": "VALIDATING",
            "error": "",
        }
        self.created.append(dict(row))
        self.rows.append(row)

    def update_state(self, session_id: str, state: str, error: str = "") -> None:
        self.states.append((session_id, state, error))
        for row in self.rows:
            if row["id"] == session_id:
                row["state"] = state
                row["error"] = error

    def finish(self, session_id: str, state: str, error: str = "") -> None:
        self.finished.append((session_id, state, error))
        self.update_state(session_id, state, error)

    def list_recent(self, limit: int = 20) -> list[dict]:
        return self.rows[-limit:]


class FakeMonitor:
    def sample(self, pid: int | None) -> EngineMetrics:
        return EngineMetrics(
            cpu_percent=1.5,
            rss_mb=2.5,
            system_cpu_percent=3.5,
            system_ram_percent=4.5,
        )


class FakeDestinationAdapter(DestinationAdapter):
    def __init__(self, platform: str, label: str, *, reachable: bool = True) -> None:
        self.platform = platform
        self.label = label
        self.reachable = reachable
        self.validated: list[tuple[str, str | None]] = []
        self.dry_runs: list[DestinationConfig] = []

    def validate(self, stream_key: str, server_url: str | None = None) -> DestinationConfig:
        key = (stream_key or "").strip()
        if not key:
            raise DestinationError("Thiếu Stream Key.")
        self.validated.append((key, server_url))
        if self.platform == "tiktok":
            if not server_url:
                raise DestinationError("Thiếu TikTok Server URL.")
            url = f"{server_url.rstrip('/')}/{key}"
            host = "push.example.com"
        else:
            url = f"rtmps://a.rtmps.youtube.com/live2/{key}"
            host = "a.rtmps.youtube.com"
        return DestinationConfig(
            platform=self.platform,
            label=self.label,
            url=url,
            stream_key=key,
            server_url=server_url or "",
            display_host=host,
        )

    def host_port(self, config: DestinationConfig) -> tuple[str, int]:
        return config.display_host, 443

    async def dry_run(self, config: DestinationConfig, timeout: float) -> dict:
        self.dry_runs.append(config)
        return {
            "platform": self.platform,
            "host": config.display_host,
            "port": 443,
            "reachable": self.reachable,
            "message": "Dry-run giả lập.",
        }


def make_destination_adapters(*, youtube_reachable: bool = True, tiktok_reachable: bool = True) -> dict[str, DestinationAdapter]:
    return {
        "youtube": FakeDestinationAdapter("youtube", "YouTube Live", reachable=youtube_reachable),
        "tiktok": FakeDestinationAdapter("tiktok", "TikTok Live", reachable=tiktok_reachable),
    }
