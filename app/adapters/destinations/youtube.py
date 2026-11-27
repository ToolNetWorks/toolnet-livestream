from __future__ import annotations

import re

from app.adapters.destinations.base import DestinationAdapter, DestinationConfig
from app.core.exceptions import DestinationError

YOUTUBE_RTMPS = "rtmps://a.rtmps.youtube.com/live2/"
YOUTUBE_KEY_PATTERN = re.compile(r"^[A-Za-z0-9_-]{10,128}$")


class YouTubeDestinationAdapter(DestinationAdapter):
    platform = "youtube"
    label = "YouTube Live"

    def validate(self, stream_key: str, server_url: str | None = None) -> DestinationConfig:
        key = (stream_key or "").strip()
        if not YOUTUBE_KEY_PATTERN.fullmatch(key):
            raise DestinationError("YouTube Stream Key không đúng định dạng (10–128 ký tự chữ, số, _ hoặc -).")
        return DestinationConfig(
            platform=self.platform,
            label=self.label,
            url=YOUTUBE_RTMPS + key,
            stream_key=key,
            display_host="a.rtmps.youtube.com",
        )

    def host_port(self, config: DestinationConfig) -> tuple[str, int]:
        return "a.rtmps.youtube.com", 443
