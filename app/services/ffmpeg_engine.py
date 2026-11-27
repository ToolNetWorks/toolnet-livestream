from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from typing import Callable

from app.adapters.destinations.base import DestinationConfig
from app.adapters.sources.base import ResolvedSource
from app.core.config import Settings
from app.core.exceptions import DestinationError, SourceError
from app.core.redaction import Redactor
from app.core.schemas import StreamSettingsInput
from app.services.process_supervisor import ProcessSupervisor

_SLAVE_RE = re.compile(r"Slave muxer #(\d+)", re.IGNORECASE)
_ERROR_PATTERNS = (
    "error opening output",
    "failed to connect",
    "connection refused",
    "connection reset",
    "broken pipe",
    "server returned 4",
    "server returned 5",
    "could not write header",
    "i/o error",
    "rtmp error",
    "slave muxer",
    "unable to open",
)


@dataclass
class EngineCallbacks:
    on_start: Callable[[int, str | None], None]
    on_log: Callable[[str, str | None], None]
    on_progress: Callable[[dict[str, str], str | None], None]
    on_destination_error: Callable[[str, str], None]
    on_exit: Callable[[int, str | None], None]


@dataclass
class EngineResult:
    exit_code: int
    stopped: bool = False
    destination_errors: dict[str, str] = field(default_factory=dict)
    error: str = ""


class FFmpegEngine:
    def __init__(self, supervisor: ProcessSupervisor, settings: Settings, redactor: Redactor) -> None:
        self.supervisor = supervisor
        self.settings = settings
        self.redactor = redactor

    def build_command(
        self,
        source: ResolvedSource,
        destinations: list[DestinationConfig],
        settings: StreamSettingsInput,
    ) -> list[str]:
        if not destinations:
            raise DestinationError("Không có đầu ra nào để phát.")
        info = source.info
        vcodec = (info.vcodec if info else "").lower()
        acodec = (info.acodec if info else "").lower()
        has_audio = bool(source.audio_url) or (bool(acodec) and acodec not in {"none", "unknown"})

        copy_video = self._should_copy_video(vcodec, settings.video_mode)
        copy_audio = self._should_copy_audio(acodec, settings.audio_mode, has_audio)

        cmd = [
            self.settings.ffmpeg_bin,
            "-hide_banner",
            "-loglevel",
            self.settings.ffmpeg_loglevel,
            "-nostdin",
            "-nostats",
        ]
        if not source.is_live and settings.replay_realtime:
            cmd.append("-re")
        cmd.extend(["-rw_timeout", "20000000", "-protocol_whitelist", "http,https,tcp,tls,crypto"])
        header_string = self._header_string(source.headers)
        if header_string:
            cmd.extend(["-headers", header_string])
        cmd.extend(["-i", source.url])
        if source.audio_url:
            cmd.extend(["-rw_timeout", "20000000", "-protocol_whitelist", "http,https,tcp,tls,crypto"])
            if header_string:
                cmd.extend(["-headers", header_string])
            cmd.extend(["-i", source.audio_url])

        cmd.extend(["-map", "0:v:0"])
        if has_audio:
            cmd.extend(["-map", "1:a:0" if source.audio_url else "0:a:0?"])

        if copy_video:
            cmd.extend(["-c:v", "copy"])
        else:
            cmd.extend(
                [
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-tune",
                    "zerolatency",
                    "-pix_fmt",
                    "yuv420p",
                    "-g",
                    "60",
                    "-crf",
                    "23",
                ]
            )

        if has_audio:
            if copy_audio:
                cmd.extend(["-c:a", "copy"])
            else:
                cmd.extend(["-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2"])

        cmd.extend(["-max_muxing_queue_size", "2048", "-progress", "pipe:1", "-stats_period", "1"])

        if len(destinations) == 1:
            cmd.extend(["-f", "flv", destinations[0].output_url])
        else:
            for destination in destinations:
                if any(char in destination.output_url for char in "|[]"):
                    raise DestinationError("URL đầu ra chứa ký tự không được phép.")
            spec = "|".join(
                f"[f=flv:onfail=ignore]{destination.output_url}" for destination in destinations
            )
            cmd.extend(["-f", "tee", spec])
        return cmd

    @staticmethod
    def _should_copy_video(vcodec: str, mode: str) -> bool:
        if mode == "transcode":
            return False
        if mode == "copy":
            if vcodec not in {"h264", "avc1"}:
                raise SourceError(f"Video codec {vcodec or 'không xác định'} không hỗ trợ copy. Chọn transcode.")
            return True
        return vcodec in {"h264", "avc1"}

    @staticmethod
    def _should_copy_audio(acodec: str, mode: str, has_audio: bool) -> bool:
        if not has_audio:
            return True
        if mode == "transcode":
            return False
        if mode == "copy":
            if acodec != "aac":
                raise SourceError(f"Audio codec {acodec or 'không xác định'} không hỗ trợ copy. Chọn transcode.")
            return True
        return acodec == "aac"

    @staticmethod
    def _header_string(headers: dict[str, str]) -> str:
        if not headers:
            return ""
        lines = [f"{key}: {value}" for key, value in headers.items() if value]
        return "\r\n".join(lines) + "\r\n" if lines else ""

    async def run(
        self,
        source: ResolvedSource,
        destinations: list[DestinationConfig],
        settings: StreamSettingsInput,
        callbacks: EngineCallbacks,
        stop_event: asyncio.Event,
    ) -> EngineResult:
        cmd = self.build_command(source, destinations, settings)
        process = await self.supervisor.spawn(cmd)
        platform = destinations[0].platform if len(destinations) == 1 else None
        callbacks.on_start(process.pid, platform)
        destination_errors: dict[str, str] = {}
        log_task = asyncio.create_task(self._read_stderr(process.stderr, destinations, callbacks, destination_errors))
        progress_task = asyncio.create_task(self._read_progress(process.stdout, callbacks, platform))
        stop_task = asyncio.create_task(self._watch_stop(process, stop_event))
        try:
            exit_code = await process.wait()
            stop_task.cancel()
            await asyncio.gather(log_task, progress_task, stop_task, return_exceptions=True)
        finally:
            for task in (log_task, progress_task, stop_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(log_task, progress_task, stop_task, return_exceptions=True)
            if process.returncode is None:
                await self.supervisor.terminate(process)
        callbacks.on_exit(exit_code, platform)
        return EngineResult(
            exit_code=exit_code,
            stopped=stop_event.is_set(),
            destination_errors=destination_errors,
            error="" if exit_code == 0 else f"FFmpeg thoát với mã {exit_code}.",
        )

    async def _watch_stop(self, process: asyncio.subprocess.Process, stop_event: asyncio.Event) -> None:
        await stop_event.wait()
        if process.returncode is None:
            await self.supervisor.terminate(process)

    async def _read_stderr(
        self,
        pipe: asyncio.StreamReader,
        destinations: list[DestinationConfig],
        callbacks: EngineCallbacks,
        destination_errors: dict[str, str],
    ) -> None:
        while line := await pipe.readline():
            text = self.redactor.redact(line.decode(errors="replace").strip())
            if not text:
                continue
            platform = self._platform_for_line(text, destinations)
            callbacks.on_log(text, platform)
            if platform and self._is_destination_error(text):
                destination_errors[platform] = text[:400]
                callbacks.on_destination_error(platform, text[:400])

    async def _read_progress(
        self,
        pipe: asyncio.StreamReader,
        callbacks: EngineCallbacks,
        platform: str | None = None,
    ) -> None:
        while line := await pipe.readline():
            text = line.decode(errors="replace").strip()
            if "=" not in text:
                continue
            key, value = text.split("=", 1)
            callbacks.on_progress({key: value}, platform)

    @staticmethod
    def _platform_for_line(text: str, destinations: list[DestinationConfig]) -> str | None:
        match = _SLAVE_RE.search(text)
        if match:
            index = int(match.group(1))
            if 0 <= index < len(destinations):
                return destinations[index].platform
            return None
        if len(destinations) == 1:
            return destinations[0].platform
        return None

    @staticmethod
    def _is_destination_error(text: str) -> bool:
        lower = text.lower()
        return any(pattern in lower for pattern in _ERROR_PATTERNS)
