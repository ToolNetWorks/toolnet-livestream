from __future__ import annotations

from urllib.parse import urlsplit

from app.adapters.sources.base import ResolvedSource, SourceAdapter, SourceInfo

VIDEO_EXTENSIONS = (".mp4", ".m4v", ".webm", ".mov", ".mkv", ".flv")


class HttpVideoSourceAdapter(SourceAdapter):
    platform = "http_video"
    platform_label = "HTTP Video / MP4"

    def can_handle(self, url: str) -> bool:
        try:
            parsed = urlsplit(url)
        except ValueError:
            return False
        if parsed.scheme.lower() not in {"http", "https"}:
            return False
        return parsed.path.lower().endswith(VIDEO_EXTENSIONS)

    async def inspect(self, url: str) -> SourceInfo:
        host = (urlsplit(url).hostname or "").lower()
        return SourceInfo(
            url=url,
            platform=self.platform,
            platform_label=self.platform_label,
            title=host,
            is_live=False,
            was_live=False,
            stream_url=url,
        )

    async def resolve(self, url: str, info: SourceInfo | None = None) -> ResolvedSource:
        if info is None:
            info = await self.inspect(url)
        return ResolvedSource(
            url=info.stream_url or url,
            platform=self.platform,
            is_live=False,
            audio_url=info.audio_url,
            headers=info.headers,
            info=info,
        )
