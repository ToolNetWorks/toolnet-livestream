from __future__ import annotations

from urllib.parse import urlsplit

from app.adapters.sources.base import ResolvedSource, SourceAdapter, SourceInfo, ytdlp_info
from app.core.exceptions import SourceError

X_HOSTS = {
    "x.com",
    "www.x.com",
    "mobile.x.com",
    "twitter.com",
    "www.twitter.com",
    "mobile.twitter.com",
}


class TwitterSourceAdapter(SourceAdapter):
    platform = "twitter"
    platform_label = "X / Twitter"

    def can_handle(self, url: str) -> bool:
        try:
            parsed = urlsplit(url)
        except ValueError:
            return False
        host = (parsed.hostname or "").lower()
        if host not in X_HOSTS:
            return False
        path = parsed.path.lower()
        return (
            "/broadcasts/" in path
            or path.startswith("/i/live")
            or "/live/" in path
            or "/status/" in path
        )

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
        urls = await self._ytdlp_urls(url, "replay/best")
        video_url = urls[0]
        audio_url = urls[1] if len(urls) == 2 else ""
        if not video_url:
            raise SourceError("X / Twitter không trả về URL video hợp lệ.")
        return ResolvedSource(
            url=video_url,
            platform=self.platform,
            is_live=bool(info.is_live),
            audio_url=audio_url,
            headers=info.headers,
            info=info,
        )
