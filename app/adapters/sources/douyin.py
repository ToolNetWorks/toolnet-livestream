from __future__ import annotations

from urllib.parse import urlsplit

from app.adapters.sources.base import ResolvedSource, SourceAdapter, SourceInfo, streamlink_info
from app.core.exceptions import SourceError


class DouyinSourceAdapter(SourceAdapter):
    platform = "douyin"
    platform_label = "Douyin Live"

    def can_handle(self, url: str) -> bool:
        try:
            host = (urlsplit(url).hostname or "").lower().rstrip(".")
        except ValueError:
            return False
        return host == "douyin.com" or host.endswith(".douyin.com")

    async def inspect(self, url: str) -> SourceInfo:
        data = await self._streamlink_json(url)
        info = streamlink_info(url, self.platform, self.platform_label, data)
        if not info.stream_url:
            raise SourceError("Douyin không trả về URL luồng. Kênh có thể đang offline hoặc cần đăng nhập.")
        if not info.title:
            info.title = "Douyin Live"
        info.is_live = True
        info.was_live = False
        return info

    async def resolve(self, url: str, info: SourceInfo | None = None) -> ResolvedSource:
        if info is None:
            info = await self.inspect(url)
        if not info.stream_url:
            raise SourceError("Không có URL luồng Douyin để phát.")
        return ResolvedSource(
            url=info.stream_url,
            platform=self.platform,
            is_live=True,
            audio_url=info.audio_url,
            headers=info.headers,
            info=info,
        )
