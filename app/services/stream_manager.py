from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections import deque
from dataclasses import dataclass, field

from app.adapters.destinations.base import DestinationAdapter, DestinationConfig
from app.adapters.destinations.registry import build_destinations
from app.adapters.sources.base import ResolvedSource, SourceInfo, format_duration
from app.core.config import Settings
from app.core.exceptions import (
    BusyError,
    DestinationError,
    SourceError,
    StreamStopped,
    ToolNetError,
    ValidationError,
)
from app.core.redaction import Redactor, display_url
from app.core.schemas import DestinationInput, StartPayload, StreamSettingsInput
from app.repositories.session_repository import SessionRepository
from app.services.destination_worker import DestinationWorker, WorkerCallbacks
from app.services.ffmpeg_engine import EngineResult, FFmpegEngine
from app.services.source_resolver import SourceResolver
from app.services.stream_monitor import StreamMonitor

logger = logging.getLogger("toolnet.stream")

BUSY_STATES = {"VALIDATING", "STARTING", "RUNNING", "RECONNECTING", "STOPPING"}
TERMINAL_STATES = {"IDLE", "COMPLETED", "STOPPED", "ERROR"}
LEGACY_PHASE = {
    "IDLE": "idle",
    "VALIDATING": "resolving",
    "STARTING": "checking",
    "RUNNING": "streaming",
    "RECONNECTING": "reconnecting",
    "STOPPING": "stopping",
    "COMPLETED": "completed",
    "STOPPED": "stopped",
    "ERROR": "failed",
}


@dataclass
class DestinationState:
    platform: str
    label: str
    host: str
    status: str = "pending"
    error: str = ""
    started_at: float | None = None
    engine_pid: int | None = None
    elapsed_media: str = "00:00:00"
    bitrate: str = "—"
    speed: str = "—"
    relay_connected: bool = False
    confirmed: bool = False

    def public(self) -> dict:
        return {
            "platform": self.platform,
            "label": self.label,
            "host": self.host,
            "status": self.status,
            "error": self.error,
            "started_at": self.started_at,
            "engine_pid": self.engine_pid,
            "elapsed_media": self.elapsed_media,
            "bitrate": self.bitrate,
            "speed": self.speed,
            "relay_connected": self.relay_connected,
            "signal_confirmed": self.confirmed,
        }


@dataclass
class StreamState:
    state: str = "IDLE"
    session_id: str = ""
    source_url: str = ""
    source_title: str = ""
    source_platform: str = ""
    source_platform_label: str = ""
    live_status: str = "unknown"
    resolution: str = "—"
    width: int | None = None
    height: int | None = None
    fps: str = "—"
    vcodec: str = ""
    acodec: str = ""
    duration: str = "—"
    destinations: dict[str, DestinationState] = field(default_factory=dict)
    started_at: float | None = None
    finished_at: float | None = None
    elapsed_media: str = "00:00:00"
    bitrate: str = "—"
    speed: str = "—"
    total_size: str = "—"
    engine_fps: str = "—"
    error: str = ""
    logs: deque[str] = field(default_factory=lambda: deque(maxlen=200))
    destination_logs: dict[str, deque[str]] = field(default_factory=dict)
    engine_pid: int | None = None
    engine_pids: list[int] = field(default_factory=list)
    cpu_percent: float = 0.0
    rss_mb: float = 0.0
    system_cpu_percent: float = 0.0
    system_ram_percent: float = 0.0

    @property
    def phase(self) -> str:
        return LEGACY_PHASE.get(self.state, self.state.lower())

    def public(self) -> dict:
        video = f"{self.vcodec.upper()} · {self.resolution}" if self.vcodec else "—"
        audio = self.acodec.upper() if self.acodec else "—"
        return {
            "state": self.state,
            "phase": self.phase,
            "session_id": self.session_id,
            "source_url": self.source_url,
            "source_title": self.source_title,
            "source_platform": self.source_platform,
            "source_platform_label": self.source_platform_label,
            "live_status": self.live_status,
            "resolution": self.resolution,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "video": video,
            "audio": audio,
            "duration": self.duration,
            "destinations": [item.public() for item in self.destinations.values()],
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed_media": self.elapsed_media,
            "bitrate": self.bitrate,
            "speed": self.speed,
            "total_size": self.total_size,
            "engine_fps": self.engine_fps,
            "cpu_percent": self.cpu_percent,
            "rss_mb": self.rss_mb,
            "system_cpu_percent": self.system_cpu_percent,
            "system_ram_percent": self.system_ram_percent,
            "engine_pid": self.engine_pid,
            "engine_pids": list(self.engine_pids),
            "error": self.error,
            "logs": list(self.logs),
            "destination_logs": {key: list(value) for key, value in self.destination_logs.items()},
            "source": {
                "url": self.source_url,
                "title": self.source_title,
                "platform": self.source_platform,
                "platform_label": self.source_platform_label,
                "live_status": self.live_status,
                "resolution": self.resolution,
                "width": self.width,
                "height": self.height,
                "fps": self.fps,
                "video_codec": self.vcodec,
                "audio_codec": self.acodec,
                "duration": self.duration,
            },
        }


@dataclass(frozen=True)
class SessionContext:
    session_id: str
    source_url: str
    resolved: ResolvedSource
    configs: tuple[DestinationConfig, ...]
    settings: StreamSettingsInput


class StreamManager:
    def __init__(
        self,
        settings: Settings,
        resolver: SourceResolver,
        engine: FFmpegEngine,
        repository: SessionRepository,
        monitor: StreamMonitor,
        redactor: Redactor,
        destination_adapters: dict[str, DestinationAdapter],
    ) -> None:
        self.settings = settings
        self.resolver = resolver
        self.engine = engine
        self.repository = repository
        self.monitor = monitor
        self.redactor = redactor
        self.destination_adapters = destination_adapters
        self.state = StreamState(logs=deque(maxlen=settings.max_log_lines))
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()
        self._session_done = asyncio.Event()
        self._context: SessionContext | None = None
        self._workers: dict[str, DestinationWorker] = {}
        self._worker_tasks: dict[str, asyncio.Task] = {}

    def status(self) -> dict:
        metrics = self.monitor.sample(self.state.engine_pid)
        self.state.cpu_percent = metrics.cpu_percent
        self.state.rss_mb = metrics.rss_mb
        self.state.system_cpu_percent = metrics.system_cpu_percent
        self.state.system_ram_percent = metrics.system_ram_percent
        return self.state.public()

    def _is_busy(self) -> bool:
        return (
            self.state.state in BUSY_STATES
            or (self._task is not None and not self._task.done())
            or bool(self._workers)
        )

    async def start(self, payload: StartPayload) -> dict:
        async with self._lock:
            if self._is_busy():
                raise BusyError("Đang có một phiên phát. Hãy dừng phiên cũ trước.")
            if not payload.authorized:
                raise ValidationError("Bạn phải xác nhận có quyền phát lại nội dung.")
            inputs = list(payload.destinations or [])
            if payload.stream_key and not any(item.platform == "youtube" for item in inputs):
                inputs.insert(0, DestinationInput(platform="youtube", stream_key=payload.stream_key))
            if not inputs:
                raise DestinationError("Chọn ít nhất một đầu ra YouTube hoặc TikTok.")
            if len(inputs) > self.settings.max_destinations:
                raise DestinationError(f"Tối đa {self.settings.max_destinations} đầu ra đồng thời.")
            configs = build_destinations(inputs, self.destination_adapters, self.settings.max_destinations)
            stream_settings = payload.settings or StreamSettingsInput()
            session_id = secrets.token_hex(8)
            self.state = StreamState(
                state="VALIDATING",
                session_id=session_id,
                source_url=display_url(payload.source_url),
                logs=deque(maxlen=self.settings.max_log_lines),
            )
            for config in configs:
                self.state.destinations[config.platform] = DestinationState(
                    platform=config.platform,
                    label=config.label,
                    host=config.display_host,
                )
                self.state.destination_logs[config.platform] = deque(maxlen=self.settings.max_log_lines)
            self._stop_event = asyncio.Event()
            self._session_done = asyncio.Event()
            self._add_secrets(payload.source_url, configs)
            self._log("Bắt đầu kiểm tra nguồn và cấu hình đầu ra...")
            self._record_create(payload.source_url, configs)
            logger.info("Session %s starting for %s", session_id, self.state.source_url)
            self._task = asyncio.create_task(
                self._run_session(payload.source_url.strip(), configs, stream_settings, session_id)
            )
            return {"ok": True, "session_id": session_id, "state": self.state.state}

    async def stop(self, platform: str | None = None) -> bool:
        async with self._lock:
            if platform:
                worker = self._workers.get(platform)
                if worker is None:
                    return False
                await worker.stop()
                self._log(f"Đã yêu cầu dừng riêng đầu ra {worker.platform}.")
                return True
            if not self._is_busy():
                return False
            if self.state.state == "STOPPING":
                return True
            self._transition("STOPPING")
            self._stop_event.set()
            self._log("Đã yêu cầu dừng phiên phát...")
            if self._task is not None and not self._task.done() and not self._workers:
                self._task.cancel()
            for worker in list(self._workers.values()):
                await worker.stop()
            return True

    async def start_destination(self, platform: str) -> dict:
        async with self._lock:
            context = self._context
            if context is None or self._task is None or self._task.done():
                raise ValidationError("Phiên phát đã kết thúc. Hãy bắt đầu một phiên mới.")
            if self._stop_event.is_set() or self.state.state == "STOPPING":
                raise ValidationError("Phiên phát đang dừng. Không thể thêm đầu ra.")
            if platform in self._workers:
                raise BusyError("Đầu ra này đang hoạt động.")
            config = next((item for item in context.configs if item.platform == platform), None)
            if config is None:
                raise ValidationError("Đầu ra này không thuộc phiên phát hiện tại.")
            destination = self.state.destinations.get(platform)
            if destination is None:
                destination = DestinationState(
                    platform=config.platform,
                    label=config.label,
                    host=config.display_host,
                )
                self.state.destinations[platform] = destination
                self.state.destination_logs[platform] = deque(maxlen=self.settings.max_log_lines)
            self._session_done.clear()
            destination.status = "connecting"
            destination.error = ""
            destination.started_at = time.time()
            destination.relay_connected = False
            worker = self._prepare_worker(context, config)
            await self._launch_worker(worker)
            if self.state.state in TERMINAL_STATES:
                self._transition("RUNNING")
            self._log(f"Đã yêu cầu khởi động lại đầu ra {config.label}.")
            return {"ok": True, "platform": platform, "state": self.state.state}

    async def shutdown(self) -> None:
        await self.stop()
        if self._task is not None and not self._task.done():
            try:
                await asyncio.wait_for(self._task, timeout=15)
            except asyncio.TimeoutError:
                self._task.cancel()
            except asyncio.CancelledError:
                pass
            await asyncio.gather(self._task, return_exceptions=True)
        for task in list(self._worker_tasks.values()):
            await asyncio.gather(task, return_exceptions=True)
        self._workers.clear()
        self._worker_tasks.clear()

    async def _run_session(
        self,
        source_url: str,
        configs: list[DestinationConfig],
        stream_settings: StreamSettingsInput,
        session_id: str,
    ) -> None:
        try:
            info = await self.resolver.inspect(source_url)
            self._check_stopped()
            self._apply_info(info)
            self._transition("STARTING")
            self._log("Đang lấy URL luồng từ nguồn...")
            resolved = await self.resolver.resolve(source_url, info)
            self._check_stopped()
            self.redactor.add_secret(resolved.url)
            if resolved.audio_url:
                self.redactor.add_secret(resolved.audio_url)
            if resolved.info is not None:
                self._apply_info(resolved.info)
            context = SessionContext(
                session_id=session_id,
                source_url=source_url,
                resolved=resolved,
                configs=tuple(configs),
                settings=stream_settings,
            )
            self._context = context
            self._session_done.clear()
            await self._start_workers(context, configs)
            self._transition("RUNNING")
            self._log("Đã xác định nguồn. Đang kết nối các đầu ra...")
            await self._session_done.wait()
            self._finalize_session()
        except StreamStopped:
            self._finalize_stopped()
        except asyncio.CancelledError:
            self._finalize_stopped()
        except (ToolNetError, ValueError, OSError) as exc:
            self._fail(exc)
        except Exception as exc:
            logger.exception("Session %s failed unexpectedly", session_id)
            self._fail(f"Có lỗi nội bộ ({type(exc).__name__}). Xem nhật ký service.")
        finally:
            self.state.finished_at = time.time()
            self.state.engine_pid = None
            for worker in list(self._workers.values()):
                await worker.shutdown()
            self.redactor.clear_secrets()
            self._context = None

    async def _start_workers(
        self,
        context: SessionContext,
        configs: list[DestinationConfig],
    ) -> None:
        workers: list[DestinationWorker] = []
        for config in configs:
            worker = self._prepare_worker(context, config)
            if worker is not None:
                workers.append(worker)
        for worker in workers:
            await self._launch_worker(worker)

    def _prepare_worker(
        self,
        context: SessionContext,
        config: DestinationConfig,
    ) -> DestinationWorker | None:
        destination = self.state.destinations.get(config.platform)
        if destination is None:
            return None
        destination.status = "connecting"
        destination.started_at = time.time()
        destination.error = ""
        worker = DestinationWorker(
            platform=config.platform,
            config=config,
            source=context.resolved,
            settings=context.settings,
            engine=self.engine,
            callbacks=self._worker_callbacks(),
        )
        self._workers[config.platform] = worker
        return worker

    async def _launch_worker(self, worker: DestinationWorker) -> None:
        try:
            await worker.start()
        except (ToolNetError, OSError, ValueError) as exc:
            await worker.shutdown()
            self._destination_error(worker.platform, str(exc))
            return
        track_task = asyncio.create_task(self._track_worker(worker.platform, worker))
        self._worker_tasks[worker.platform] = track_task

    async def _track_worker(self, platform: str, worker: DestinationWorker) -> None:
        try:
            result = await worker.wait()
        except Exception as exc:
            result = EngineResult(exit_code=1, error=str(exc))
        self._worker_tasks.pop(platform, None)
        if self._workers.get(platform) is worker:
            self._workers.pop(platform, None)
        self._on_worker_finished(platform, result)

    def _on_worker_finished(self, platform: str, result: EngineResult) -> None:
        destination = self.state.destinations.get(platform)
        if destination is None:
            self._maybe_finish_session()
            return
        for error_platform, message in result.destination_errors.items():
            self._destination_error(error_platform, message)
        if result.stopped or self._stop_event.is_set() and destination.status == "stopped":
            destination.status = "stopped"
            self._log(f"Đầu ra {destination.label} đã dừng.", platform)
        elif result.exit_code != 0 or result.error:
            destination.status = "error"
            destination.error = self.redactor.redact(result.error or "FFmpeg dừng do lỗi.")[:400]
            self._log(f"Đầu ra {destination.label} gặp lỗi: {destination.error}", platform)
        elif destination.status != "error":
            destination.status = "completed"
            self._log(f"Đầu ra {destination.label} đã phát hết nguồn.", platform)
        destination.engine_pid = None
        self._remove_engine_pid(platform)
        self._maybe_finish_session()

    def _maybe_finish_session(self) -> None:
        if not self._workers and (self._task is None or not self._task.done()):
            self._session_done.set()

    def _worker_callbacks(self) -> WorkerCallbacks:
        return WorkerCallbacks(
            on_start=self._on_engine_start,
            on_log=self._log,
            on_progress=self._on_progress,
            on_destination_error=self._destination_error,
            on_exit=self._on_engine_exit,
            on_connected=self._on_relay_connected,
            on_relay_error=self._on_relay_error,
        )

    def _on_engine_start(self, pid: int, platform: str | None = None) -> None:
        self.state.engine_pid = self.state.engine_pid or pid
        if pid not in self.state.engine_pids:
            self.state.engine_pids.append(pid)
        if self.state.started_at is None:
            self.state.started_at = time.time()
        destination = self.state.destinations.get(platform or "")
        if destination is not None:
            destination.engine_pid = pid
            if destination.status == "pending":
                destination.status = "connecting"
                destination.started_at = time.time()
        self._log("FFmpeg đã khởi động. Đang kết nối đầu ra...", platform)

    def _on_engine_exit(self, code: int, platform: str | None = None) -> None:
        self._remove_engine_pid(platform)
        self._log(f"FFmpeg của đầu ra {platform or 'chung'} đã thoát với mã {code}.", platform)

    def _remove_engine_pid(self, platform: str | None) -> None:
        if platform and platform in self.state.destinations:
            self.state.destinations[platform].engine_pid = None
        if not self._workers:
            self.state.engine_pids.clear()
            self.state.engine_pid = None
            return
        active_pids = [worker.pid for worker in self._workers.values() if worker.pid is not None]
        self.state.engine_pids = active_pids
        self.state.engine_pid = active_pids[0] if active_pids else None

    def _on_relay_connected(self, platform: str) -> None:
        destination = self.state.destinations.get(platform)
        if destination is None:
            return
        destination.relay_connected = True
        destination.confirmed = False
        if destination.status in {"pending", "connecting"}:
            destination.status = "running"
            destination.started_at = destination.started_at or time.time()
        self._log(f"Đã kết nối TCP tới máy chủ {destination.label}. Chưa xác nhận LIVE.", platform)

    def _on_relay_error(self, platform: str, message: str) -> None:
        self._destination_error(platform, message)

    def _on_progress(self, data: dict[str, str], platform: str | None = None) -> None:
        parsed = self._parse_progress(data)
        if "out_time" in parsed:
            self.state.elapsed_media = parsed["out_time"]
        if "bitrate" in parsed:
            self.state.bitrate = parsed["bitrate"]
        if "speed" in parsed:
            self.state.speed = parsed["speed"]
        if "total_size" in parsed:
            self.state.total_size = parsed["total_size"]
        if "fps" in parsed:
            self.state.engine_fps = parsed["fps"]
        destination = self.state.destinations.get(platform or "")
        if destination is not None:
            for key in ("out_time", "bitrate", "speed"):
                if key in parsed:
                    setattr(destination, {"out_time": "elapsed_media", "bitrate": "bitrate", "speed": "speed"}[key], parsed[key])
            if destination.status in {"pending", "connecting"} and not destination.error:
                destination.status = "running"
                destination.started_at = destination.started_at or time.time()

    @staticmethod
    def _parse_progress(data: dict[str, str]) -> dict[str, str]:
        parsed: dict[str, str] = {}
        if "out_time" in data:
            value = data["out_time"].partition(".")[0]
            if value and value != "N/A":
                parsed["out_time"] = value
        if data.get("bitrate") not in {"", "N/A", None}:
            parsed["bitrate"] = data.get("bitrate", "")
        if data.get("speed") not in {"", "N/A", None}:
            parsed["speed"] = data.get("speed", "")
        if str(data.get("total_size", "")).isdigit():
            parsed["total_size"] = f"{int(data['total_size']) / 1048576:.1f} MB"
        if data.get("fps") not in {"", "N/A", None}:
            parsed["fps"] = data.get("fps", "")
        return parsed

    def _destination_error(self, platform: str, message: str) -> None:
        destination = self.state.destinations.get(platform)
        if destination is None:
            return
        destination.status = "error"
        destination.error = self.redactor.redact(message)[:400]
        self._log(f"Đầu ra {destination.label} gặp lỗi: {destination.error}", platform)

    def _apply_info(self, info: SourceInfo) -> None:
        self.state.source_title = info.title or self.state.source_url
        self.state.source_platform = info.platform
        self.state.source_platform_label = info.platform_label
        self.state.live_status = info.live_status
        self.state.resolution = info.resolution
        self.state.width = info.width
        self.state.height = info.height
        self.state.fps = self._format_fps(info.fps)
        self.state.vcodec = info.vcodec
        self.state.acodec = info.acodec
        self.state.duration = format_duration(info.duration)

    @staticmethod
    def _format_fps(value: float | None) -> str:
        if not value:
            return "—"
        text = f"{value:.2f}".rstrip("0").rstrip(".")
        return text or "—"

    def _finalize_session(self) -> None:
        self.state.engine_pid = None
        self.state.engine_pids.clear()
        if self._stop_event.is_set() or self.state.state == "STOPPING":
            self._finalize_stopped()
            return
        destinations = list(self.state.destinations.values())
        errors = [item for item in destinations if item.status == "error"]
        if errors and len(errors) >= len(destinations):
            first_error = errors[0].error or "Lỗi không xác định."
            self.state.error = (
                f"Tất cả đầu ra đều lỗi. {first_error} Không tự phát lại để tránh trùng nội dung."
            )
            self._transition("ERROR")
            self._log(f"LỖI: {self.state.error}")
        else:
            if errors:
                self.state.error = "Một số đầu ra lỗi; các đầu ra còn lại đã hoàn tất."
            for destination in destinations:
                if destination.status not in {"error", "stopped"}:
                    destination.status = "completed"
            self._transition("COMPLETED")
            self._log("Đã phát hết nguồn và đóng các kết nối đầu ra.")
        self._finish_record()

    def _finalize_stopped(self) -> None:
        for destination in self.state.destinations.values():
            if destination.status not in {"error", "completed"}:
                destination.status = "stopped"
        self.state.engine_pid = None
        self.state.engine_pids.clear()
        self._transition("STOPPED")
        self._log("Đã dừng phiên phát.")
        self._finish_record()

    def _fail(self, exc: Exception | str) -> None:
        message = self.redactor.redact(str(exc)).strip()[:500]
        if not message:
            message = "Không thể bắt đầu phiên phát."
        self.state.error = message
        for destination in self.state.destinations.values():
            if destination.status != "error":
                destination.status = "error"
                destination.error = message
        self._transition("ERROR")
        self._log(f"LỖI: {message}")
        self._finish_record()
        logger.warning("Session %s failed: %s", self.state.session_id, message)

    def _check_stopped(self) -> None:
        if self._stop_event.is_set():
            raise StreamStopped()

    def _transition(self, state: str) -> None:
        self.state.state = state
        try:
            self.repository.update_state(self.state.session_id, state, self.state.error)
        except Exception:
            logger.exception("Cannot persist session state %s", state)

    def _finish_record(self) -> None:
        try:
            self.repository.finish(self.state.session_id, self.state.state, self.state.error)
        except Exception:
            logger.exception("Cannot persist finished session")

    def _record_create(self, source_url: str, configs: list[DestinationConfig]) -> None:
        try:
            self.repository.create(
                self.state.session_id,
                display_url(source_url),
                self.state.source_platform,
                self.state.source_title,
                [config.platform for config in configs],
            )
        except Exception:
            logger.exception("Cannot create session record")

    def _add_secrets(self, source_url: str, configs: list[DestinationConfig]) -> None:
        self.redactor.add_secret(source_url)
        for config in configs:
            self.redactor.add_secret(config.stream_key)
            self.redactor.add_secret(config.url)
            if config.server_url:
                self.redactor.add_secret(config.server_url)

    def _log(self, message: str, platform: str | None = None) -> None:
        text = self.redactor.redact(message).strip()
        if not text:
            return
        line = f"{time.strftime('%H:%M:%S')}  {text[:500]}"
        self.state.logs.append(line)
        if platform and platform in self.state.destination_logs:
            self.state.destination_logs[platform].append(line)
