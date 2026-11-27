from __future__ import annotations

import re
from urllib.parse import quote, urlsplit

from app.adapters.destinations.base import DestinationAdapter, DestinationConfig
from app.core.exceptions import DestinationError
from app.core.security import validate_rtmp_url

TIKTOK_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._~=-]{1,256}$")


class TikTokDestinationAdapter(DestinationAdapter):
    platform = "tiktok"
    label = "TikTok Live"

    def validate(self, stream_key: str, server_url: str | None = None) -> DestinationConfig:
        if not server_url or not server_url.strip():
            raise DestinationError(
                "TikTok cần Server URL RTMP/RTMPS. Chỉ dùng khi tài khoản của bạn đã được TikTok cấp quyền Live RTMP."
            )
        key = (stream_key or "").strip()
        if not TIKTOK_KEY_PATTERN.fullmatch(key):
            raise DestinationError(
                "TikTok Stream Key không đúng định dạng. Không dùng ký tự khoảng trắng, dấu /, ? hoặc #."
            )
        try:
            host, _port, server = validate_rtmp_url(server_url)
        except ValueError as exc:
            raise DestinationError(str(exc)) from exc
        base = server.rstrip("/")
        encoded_key = quote(key, safe="-._~=")
        return DestinationConfig(
            platform=self.platform,
            label=self.label,
            url=f"{base}/{encoded_key}",
            stream_key=key,
            server_url=server,
            display_host=host,
        )

    def host_port(self, config: DestinationConfig) -> tuple[str, int]:
        parsed = urlsplit(config.server_url)
        scheme = parsed.scheme.lower()
        port = parsed.port or (443 if scheme == "rtmps" else 1935)
        return parsed.hostname or config.display_host, port
