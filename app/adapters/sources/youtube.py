from __future__ import annotations

from urllib.parse import urlsplit

from app.adapters.sources.base import ResolvedSource, SourceAdapter, SourceInfo, ytdlp_info
from app.core.exceptions import SourceError

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}


class YouTubeSourceAdapter(SourceAdapter):
    platform = "youtube"
    platform_label = "YouTube Live / VOD"

    def can_handle(self, url: str) -> bool:
        try:
            host = (urlsplit(url).hostname or "").lower().rstrip(".")
        except ValueError:
            return False
        return host in YOUTUBE_HOSTS

    async def inspect(self, url: str) -> SourceInfo:
        data = await self._ytdlp_json(url)
        return ytdlp_info(url, self.platform, self.platform_label, data)

    async def resolve(self, url: str, info: SourceInfo | None = None) -> ResolvedSource:
        if info is None:
            info = await self.inspect(url)
        if info.stream_url:
            return ResolvedSource(
                url=info.stream_url,
                platform=self.platform,
                is_live=bool(info.is_live),
                audio_url=info.audio_url,
                headers=info.headers,
                info=info,
            )
        urls = await self._ytdlp_urls(url, "bv*+ba/b")
        video_url = urls[0]
        audio_url = urls[1] if len(urls) == 2 else ""
        if not video_url:
            raise SourceError("YouTube không trả về URL video hợp lệ.")
        return ResolvedSource(
            url=video_url,
            platform=self.platform,
            is_live=bool(info.is_live),
            audio_url=audio_url,
            headers=info.headers,
            info=info,
        )
