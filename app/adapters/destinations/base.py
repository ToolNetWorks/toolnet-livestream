from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.core.security import resolve_public_host


@dataclass(frozen=True)
class DestinationConfig:
    platform: str
    label: str
    url: str
    stream_key: str
    server_url: str = ""
    display_host: str = ""
    relay_url: str = ""

    @property
    def output_url(self) -> str:
        return self.relay_url or self.url

    def public(self) -> dict:
        return {
            "platform": self.platform,
            "label": self.label,
            "host": self.display_host,
            "protocol": urlsplit(self.url).scheme.lower(),
        }


class DestinationAdapter(ABC):
    platform = "generic"
    label = "Đầu ra"

    @abstractmethod
    def validate(self, stream_key: str, server_url: str | None = None) -> DestinationConfig:
        raise NotImplementedError

    @abstractmethod
    def host_port(self, config: DestinationConfig) -> tuple[str, int]:
        raise NotImplementedError

    async def dry_run(self, config: DestinationConfig, timeout: float) -> dict:
        host, port = self.host_port(config)
        try:
            addresses = resolve_public_host(host, port)
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(addresses[0], port),
                timeout=timeout,
            )
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                pass
            return {
                "platform": self.platform,
                "host": host,
                "port": port,
                "reachable": True,
                "message": "Kết nối TCP tới server đầu ra thành công. Chưa gửi stream key và chưa phát thử.",
            }
        except (asyncio.TimeoutError, OSError, ValueError) as exc:
            return {
                "platform": self.platform,
                "host": host,
                "port": port,
                "reachable": False,
                "message": f"Không kết nối được tới server đầu ra: {type(exc).__name__}. Chưa gửi stream key.",
            }
