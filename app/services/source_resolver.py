from __future__ import annotations

import json
from dataclasses import dataclass

from app.adapters.sources.base import (
    ResolvedSource,
    SourceAdapter,
    SourceInfo,
    parse_fps,
    parse_float,
    parse_int,
)
from app.adapters.sources.registry import find_source_adapter
from app.core.config import Settings
from app.core.exceptions import SourceError, ToolNetError
from app.core.security import validate_public_url
from app.services.process_supervisor import ProcessSupervisor


@dataclass
class ProbeResult:
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    vcodec: str = ""
    acodec: str = ""
    duration: float | None = None
    has_video: bool = False
    has_audio: bool = False


class MediaProbe:
    def __init__(self, runner: ProcessSupervisor, settings: Settings) -> None:
        self.runner = runner
        self.settings = settings

    async def probe(self, url: str, headers: dict[str, str] | None = None) -> ProbeResult:
        cmd = [
            self.settings.ffprobe_bin,
            "-v",
            "error",
            "-rw_timeout",
            "15000000",
            "-protocol_whitelist",
            "http,https,tcp,tls,crypto",
        ]
        header_string = self._header_string(headers)
        if header_string:
            cmd.extend(["-headers", header_string])
        cmd.extend(
            [
                "-show_entries",
                "format=duration,format_name:stream=codec_type,codec_name,width,height,avg_frame_rate",
                "-of",
                "json",
                "-i",
                url,
            ]
        )
        result = await self.runner.run_capture(cmd, timeout=self.settings.probe_timeout)
        if result.returncode != 0:
            raise SourceError("Không kiểm tra được codec nguồn. Nguồn có thể đã kết thúc hoặc chặn truy cập.")
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise SourceError("Không đọc được thông tin codec từ nguồn.") from exc
        streams = data.get("streams") if isinstance(data, dict) else None
        if not isinstance(streams, list):
            raise SourceError("Nguồn không trả về thông tin luồng hợp lệ.")
        video = next((item for item in streams if item.get("codec_type") == "video"), None)
        audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
        if video is None:
            raise SourceError("Nguồn không có luồng video để tiếp sóng.")
        format_info = data.get("format") if isinstance(data.get("format"), dict) else {}
        return ProbeResult(
            width=parse_int(video.get("width")),
            height=parse_int(video.get("height")),
            fps=parse_fps(video.get("avg_frame_rate")),
            vcodec=str(video.get("codec_name") or ""),
            acodec=str(audio.get("codec_name") or "") if audio else "",
            duration=parse_float(format_info.get("duration")),
            has_video=True,
            has_audio=audio is not None,
        )

    async def probe_pair(
        self,
        video_url: str,
        audio_url: str,
        headers: dict[str, str] | None = None,
    ) -> ProbeResult:
        video = await self.probe(video_url, headers)
        if not audio_url:
            return video
        audio = await self.probe(audio_url, headers)
        if not audio.has_audio:
            raise SourceError("Luồng âm thanh riêng của nguồn không hợp lệ.")
        video.acodec = audio.acodec
        video.has_audio = True
        return video

    @staticmethod
    def _header_string(headers: dict[str, str] | None) -> str:
        if not headers:
            return ""
        lines = [f"{key}: {value}" for key, value in headers.items() if value]
        return "\r\n".join(lines) + "\r\n" if lines else ""


class SourceResolver:
    def __init__(
        self,
        adapters: list[SourceAdapter],
        probe: MediaProbe,
        settings: Settings,
    ) -> None:
        self.adapters = adapters
        self.probe = probe
        self.settings = settings

    def _validate(self, url: str) -> str:
        return validate_public_url(
            url,
            allow_custom_domains=self.settings.allow_custom_domains,
            source_hosts=self.settings.source_hosts,
        )

    async def inspect(self, url: str) -> SourceInfo:
        validated = self._validate(url)
        adapter = find_source_adapter(validated, self.adapters)
        info = await adapter.inspect(validated)
        if info.stream_url:
            await self._enrich(info)
        return info

    async def resolve(self, url: str, info: SourceInfo | None = None) -> ResolvedSource:
        validated = self._validate(url)
        if info is None:
            info = await self.inspect(validated)
        adapter = find_source_adapter(validated, self.adapters)
        resolved = await adapter.resolve(validated, info)
        video_url = self._validate(resolved.url)
        audio_url = self._validate(resolved.audio_url) if resolved.audio_url else ""
        try:
            probe = await self.probe.probe_pair(video_url, audio_url, resolved.headers)
        except (SourceError, ToolNetError, OSError) as exc:
            raise SourceError(str(exc)) from exc
        self._apply_probe(info, probe)
        if info.is_live is None:
            info.is_live = not (probe.duration is not None and probe.duration > 0)
        return ResolvedSource(
            url=video_url,
            platform=resolved.platform,
            is_live=bool(info.is_live),
            audio_url=audio_url,
            headers=resolved.headers,
            info=info,
        )

    async def _enrich(self, info: SourceInfo) -> None:
        if not info.stream_url:
            return
        if info.width and info.height and info.vcodec and info.acodec:
            return
        try:
            probe = await self.probe.probe(info.stream_url, info.headers)
        except (SourceError, ToolNetError, OSError):
            return
        self._apply_probe(info, probe)

    @staticmethod
    def _apply_probe(info: SourceInfo, probe: ProbeResult) -> None:
        if probe.width:
            info.width = probe.width
        if probe.height:
            info.height = probe.height
        if probe.fps:
            info.fps = probe.fps
        if probe.vcodec:
            info.vcodec = probe.vcodec
        if probe.acodec:
            info.acodec = probe.acodec
        if probe.duration is not None:
            info.duration = probe.duration
        if info.is_live is None:
            info.is_live = not (probe.duration is not None and probe.duration > 0)
