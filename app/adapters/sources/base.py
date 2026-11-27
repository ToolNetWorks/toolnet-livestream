from __future__ import annotations

import json
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings
from app.core.exceptions import SourceError
from app.core.redaction import display_url
from app.services.process_supervisor import ProcessSupervisor

SAFE_HEADER_NAMES = {"user-agent", "referer", "origin", "accept", "accept-language"}


@dataclass
class SourceInfo:
    url: str
    platform: str
    platform_label: str
    title: str = ""
    is_live: bool | None = None
    was_live: bool | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    vcodec: str = ""
    acodec: str = ""
    duration: float | None = None
    stream_url: str = ""
    audio_url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def resolution(self) -> str:
        if self.width and self.height:
            return f"{self.width}×{self.height}"
        return "—"

    @property
    def live_status(self) -> str:
        if self.is_live is True:
            return "live"
        if self.is_live is False or self.was_live is True:
            return "replay"
        return "unknown"

    def public(self) -> dict:
        return {
            "url": display_url(self.url),
            "platform": self.platform,
            "platform_label": self.platform_label,
            "title": self.title[:300],
            "is_live": self.is_live,
            "was_live": self.was_live,
            "live_status": self.live_status,
            "resolution": self.resolution,
            "width": self.width,
            "height": self.height,
            "fps": round(self.fps, 3) if self.fps else None,
            "video_codec": self.vcodec,
            "audio_codec": self.acodec,
            "duration": format_duration(self.duration),
            "duration_seconds": round(self.duration, 3) if self.duration is not None else None,
        }


@dataclass
class ResolvedSource:
    url: str
    platform: str
    is_live: bool
    audio_url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    info: SourceInfo | None = None


class SourceAdapter(ABC):
    platform = "generic"
    platform_label = "Nguồn tổng quát"

    def __init__(self, runner: ProcessSupervisor, settings: Settings) -> None:
        self.runner = runner
        self.settings = settings

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def inspect(self, url: str) -> SourceInfo:
        raise NotImplementedError

    @abstractmethod
    async def resolve(self, url: str, info: SourceInfo | None = None) -> ResolvedSource:
        raise NotImplementedError

    async def get_metadata(self, url: str) -> SourceInfo:
        return await self.inspect(url)

    async def _ytdlp_json(self, url: str) -> dict[str, Any]:
        cmd = [
            sys.executable,
            "-m",
            self.settings.ytdlp_module,
            "--no-playlist",
            "--no-warnings",
            "--no-progress",
            "--socket-timeout",
            "20",
            "--retries",
            "2",
            "-J",
            "--",
            url,
        ]
        result = await self.runner.run_capture(cmd, timeout=self.settings.resolve_timeout)
        if result.returncode != 0:
            raise SourceError("yt-dlp không đọc được nguồn này. Nguồn có thể cần đăng nhập, bị giới hạn hoặc không công khai.")
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise SourceError("Không đọc được metadata nguồn từ yt-dlp.") from exc
        if not isinstance(data, dict):
            raise SourceError("Metadata nguồn không hợp lệ.")
        if data.get("_type") == "playlist" and data.get("entries"):
            entries = [entry for entry in data["entries"] if isinstance(entry, dict)]
            if not entries:
                raise SourceError("Playlist nguồn không có mục hợp lệ.")
            return entries[0]
        return data

    async def _ytdlp_urls(self, url: str, format_selector: str) -> list[str]:
        cmd = [
            sys.executable,
            "-m",
            self.settings.ytdlp_module,
            "--no-playlist",
            "--no-warnings",
            "--no-progress",
            "--socket-timeout",
            "20",
            "--retries",
            "2",
            "-f",
            format_selector,
            "-g",
            "--",
            url,
        ]
        result = await self.runner.run_capture(cmd, timeout=self.settings.resolve_timeout)
        if result.returncode != 0:
            raise SourceError("Không lấy được URL luồng từ nguồn. Hãy kiểm tra lại URL hoặc quyền truy cập.")
        urls = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        if not urls:
            raise SourceError("Nguồn không trả về URL luồng video.")
        if len(urls) > 2:
            raise SourceError("Nguồn trả về quá nhiều luồng. Hãy chọn một video hoặc livestream cụ thể.")
        return urls

    async def _streamlink_json(self, url: str) -> dict[str, Any]:
        cmd = [
            sys.executable,
            "-m",
            self.settings.streamlink_module,
            "--json",
            "--no-version-check",
            "--stream-timeout",
            "20",
            url,
            "best",
        ]
        result = await self.runner.run_capture(cmd, timeout=self.settings.resolve_timeout)
        if result.returncode != 0:
            raise SourceError("Streamlink không đọc được nguồn này. Nguồn có thể offline, cần đăng nhập hoặc chưa được hỗ trợ.")
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise SourceError("Không đọc được metadata nguồn từ Streamlink.") from exc
        if not isinstance(data, dict):
            raise SourceError("Metadata nguồn không hợp lệ.")
        return data


def parse_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_fps(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value)
    if "/" in text:
        numerator, denominator = text.split("/", 1)
        try:
            denominator_value = float(denominator)
            if denominator_value == 0:
                return None
            return float(numerator) / denominator_value
        except (TypeError, ValueError):
            return None
    return parse_float(text)


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def sanitize_headers(headers: Any) -> dict[str, str]:
    if not isinstance(headers, dict):
        return {}
    cleaned: dict[str, str] = {}
    for key, value in headers.items():
        name = str(key).strip()
        if name.lower() not in SAFE_HEADER_NAMES:
            continue
        text = str(value).replace("\r", "").replace("\n", "").strip()
        if text and len(text) <= 2048:
            cleaned[name] = text
    return cleaned


def ytdlp_info(url: str, platform: str, platform_label: str, data: dict[str, Any]) -> SourceInfo:
    live_status = str(data.get("live_status") or "")
    is_live = data.get("is_live")
    if is_live is None:
        if live_status == "is_live":
            is_live = True
        elif live_status in {"was_live", "not_live", "post_live"}:
            is_live = False
    was_live = data.get("was_live")
    if was_live is None and live_status == "was_live":
        was_live = True
    title = str(data.get("title") or data.get("fulltitle") or "").strip()
    return SourceInfo(
        url=url,
        platform=platform,
        platform_label=platform_label,
        title=title,
        is_live=is_live,
        was_live=was_live,
        width=parse_int(data.get("width")),
        height=parse_int(data.get("height")),
        fps=parse_fps(data.get("fps")),
        vcodec=str(data.get("vcodec") or ""),
        acodec=str(data.get("acodec") or ""),
        duration=parse_float(data.get("duration")),
        headers=sanitize_headers(data.get("http_headers")),
        extra={
            "extractor": str(data.get("extractor_key") or data.get("extractor") or ""),
            "id": str(data.get("id") or ""),
        },
    )


def streamlink_info(url: str, platform: str, platform_label: str, data: dict[str, Any]) -> SourceInfo:
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    title = str(metadata.get("title") or "").strip()
    stream_url = str(data.get("url") or data.get("master") or "").strip()
    return SourceInfo(
        url=url,
        platform=platform,
        platform_label=platform_label,
        title=title,
        is_live=True,
        was_live=False,
        stream_url=stream_url,
        headers=sanitize_headers(data.get("headers")),
        extra={
            "author": str(metadata.get("author") or ""),
            "id": str(metadata.get("id") or ""),
            "stream_type": str(data.get("type") or ""),
        },
    )
