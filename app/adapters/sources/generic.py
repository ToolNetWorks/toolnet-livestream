from __future__ import annotations

from urllib.parse import urlsplit

from app.adapters.sources.base import (
    ResolvedSource,
    SourceAdapter,
    SourceInfo,
    streamlink_info,
    ytdlp_info,
)
from app.core.exceptions import SourceError, ToolNetError


class GenericSourceAdapter(SourceAdapter):
    platform = "generic"
    platform_label = "Nguồn tương thích yt-dlp / Streamlink"

    def can_handle(self, url: str) -> bool:
        try:
            return urlsplit(url).scheme.lower() in {"http", "https"}
        except ValueError:
            return False

    async def inspect(self, url: str) -> SourceInfo:
        try:
            data = await self._ytdlp_json(url)
            info = ytdlp_info(url, self.platform, self.platform_label, data)
            extractor = str(info.extra.get("extractor") or "").strip()
            if extractor:
                info.platform_label = f"{self.platform_label} · {extractor}"
            return info
        except (SourceError, ToolNetError, OSError):
            pass
        try:
            data = await self._streamlink_json(url)
            info = streamlink_info(url, self.platform, self.platform_label, data)
            if not info.stream_url:
                raise SourceError("Streamlink không trả về URL luồng.")
            return info
        except (SourceError, ToolNetError, OSError) as exc:
            raise SourceError(
                "Nguồn chưa được yt-dlp hoặc Streamlink hỗ trợ. "
                "Không thử vượt DRM hoặc cơ chế bảo vệ quyền truy cập."
            ) from exc

    async def resolve(self, url: str, info: SourceInfo | None = None) -> ResolvedSource:
        if info is None:
            info = await self.inspect(url)
        if info.stream_url:
            return ResolvedSource(
                url=info.stream_url,
                platform=self.platform,
                is_live=self._is_live(info),
                audio_url=info.audio_url,
                headers=info.headers,
                info=info,
            )
        try:
            urls = await self._ytdlp_urls(url, "bv*+ba/b")
        except (SourceError, ToolNetError, OSError):
            data = await self._streamlink_json(url)
            stream_info = streamlink_info(url, self.platform, self.platform_label, data)
            if not stream_info.stream_url:
                raise SourceError("Không lấy được URL luồng từ nguồn.")
            return ResolvedSource(
                url=stream_info.stream_url,
                platform=self.platform,
                is_live=True,
                headers=stream_info.headers,
                info=stream_info,
            )
        return ResolvedSource(
            url=urls[0],
            platform=self.platform,
            is_live=self._is_live(info),
            audio_url=urls[1] if len(urls) == 2 else "",
            headers=info.headers,
            info=info,
        )

    def _is_live(self, info: SourceInfo) -> bool:
        if info.is_live is not None:
            return info.is_live
        return info.duration is None or info.duration <= 0
