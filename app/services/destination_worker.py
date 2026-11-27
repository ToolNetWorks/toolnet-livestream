from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, replace

from app.adapters.destinations.base import DestinationConfig
from app.adapters.sources.base import ResolvedSource
from app.core.exceptions import ToolNetError
from app.core.schemas import StreamSettingsInput
from app.services.ffmpeg_engine import EngineCallbacks, EngineResult, FFmpegEngine
from app.services.local_relay import LocalRelay, RelayCallbacks


@dataclass(frozen=True)
class WorkerCallbacks:
    on_start: Callable[..., None]
    on_log: Callable[..., None]
    on_progress: Callable[..., None]
    on_destination_error: Callable[..., None]
    on_exit: Callable[..., None]
    on_connected: Callable[..., None]
    on_relay_error: Callable[..., None]


class DestinationWorker:
    def __init__(
        self,
        *,
        platform: str,
        config: DestinationConfig,
        source: ResolvedSource,
        settings: StreamSettingsInput,
        engine: FFmpegEngine,
        callbacks: WorkerCallbacks,
    ) -> None:
        self.platform = platform
        self.config = config
        self.source = source
        self.settings = settings
        self.engine = engine
        self.callbacks = callbacks
        self.stop_event = asyncio.Event()
        self.relay = LocalRelay(
            config,
            RelayCallbacks(
                on_connected=self._relay_connected,
                on_error=self._relay_error,
            ),
        )
        self.task: asyncio.Task | None = None
        self.pid: int | None = None

    @property
    def active(self) -> bool:
        return self.task is not None and not self.task.done()

    async def start(self) -> None:
        if self.active:
            return
        local_url = await self.relay.start()
        output_config = replace(self.config, relay_url=local_url)
        engine_callbacks = EngineCallbacks(
            on_start=self._on_start,
            on_log=self.callbacks.on_log,
            on_progress=self._on_progress,
            on_destination_error=self.callbacks.on_destination_error,
            on_exit=self._on_exit,
        )
        self.task = asyncio.create_task(
            self.engine.run(
                self.source,
                [output_config],
                self.settings,
                engine_callbacks,
                self.stop_event,
            )
        )

    async def wait(self) -> EngineResult:
        if self.task is None:
            return EngineResult(exit_code=0, stopped=True)
        try:
            result = await self.task
        except asyncio.CancelledError:
            result = EngineResult(exit_code=0, stopped=True)
        except (ToolNetError, OSError, ValueError) as exc:
            result = EngineResult(exit_code=1, stopped=self.stop_event.is_set(), error=str(exc))
        finally:
            await self.relay.close()
        return result

    async def stop(self) -> None:
        self.stop_event.set()
        await self.relay.close()
        if self.task is not None and not self.task.done():
            self.task.cancel()

    async def shutdown(self) -> None:
        await self.stop()
        if self.task is not None and not self.task.done():
            await asyncio.gather(self.task, return_exceptions=True)

    def _on_start(self, pid: int, platform: str | None = None) -> None:
        self.pid = pid
        self.callbacks.on_start(pid, self.platform)

    def _on_progress(self, data: dict[str, str], platform: str | None = None) -> None:
        self.callbacks.on_progress(data, self.platform)

    def _on_exit(self, code: int, platform: str | None = None) -> None:
        self.callbacks.on_exit(code, self.platform)

    async def _relay_connected(self) -> None:
        self.callbacks.on_connected(self.platform)

    async def _relay_error(self, message: str) -> None:
        self.callbacks.on_relay_error(self.platform, message)
