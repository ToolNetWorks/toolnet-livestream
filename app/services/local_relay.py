from __future__ import annotations

import asyncio
import ssl
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from app.adapters.destinations.base import DestinationConfig
from app.core.exceptions import ToolNetError
from app.core.security import resolve_public_host


@dataclass(frozen=True)
class RelayCallbacks:
    on_connected: Callable[[], Awaitable[None]] | None = None
    on_error: Callable[[str], Awaitable[None]] | None = None


class LocalRelay:
    def __init__(
        self,
        config: DestinationConfig,
        callbacks: RelayCallbacks | None = None,
        *,
        resolver: Callable[[str, int], list[str]] = resolve_public_host,
    ) -> None:
        self.config = config
        self.callbacks = callbacks or RelayCallbacks()
        self.resolver = resolver
        self.server: asyncio.AbstractServer | None = None
        self.port: int = 0
        self._connections: set[tuple[asyncio.StreamReader, asyncio.StreamWriter]] = set()

    @property
    def url(self) -> str:
        return f"rtmp://127.0.0.1:{self.port}/live"

    @property
    def active(self) -> bool:
        return self.server is not None

    async def start(self) -> str:
        if self.server is not None:
            return self.url
        self.server = await asyncio.start_server(self._handle, host="127.0.0.1", port=0)
        sockets = self.server.sockets or []
        if not sockets:
            await self.close()
            raise ToolNetError("Không tạo được cổng relay nội bộ.")
        self.port = int(sockets[0].getsockname()[1])
        return self.url

    async def close(self) -> None:
        if self.server is not None:
            self.server.close()
            try:
                await self.server.wait_closed()
            except (ConnectionError, OSError):
                pass
            self.server = None
        for reader, writer in tuple(self._connections):
            writer.close()
        self.port = 0

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        pair = (reader, writer)
        self._connections.add(pair)
        try:
            await self._bridge(reader, writer)
        except (asyncio.CancelledError, ConnectionError, OSError, ValueError, ToolNetError):
            await self._notify_error("Không chuyển tiếp được luồng tới máy chủ đích.")
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                pass
            self._connections.discard(pair)

    async def _bridge(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        parsed = urlsplit(self.config.url)
        host = parsed.hostname or ""
        if not host:
            raise ToolNetError("Địa chỉ đầu ra không hợp lệ.")
        scheme = parsed.scheme.lower()
        port = parsed.port or (443 if scheme == "rtmps" else 1935)
        addresses = self.resolver(host, port)
        if not addresses:
            raise ToolNetError("Không phân giải được máy chủ đầu ra.")
        kwargs: dict[str, Any] = {}
        if scheme == "rtmps":
            context = ssl.create_default_context()
            kwargs.update(ssl=context, server_hostname=host)
        remote_reader, remote_writer = await asyncio.open_connection(addresses[0], port, **kwargs)
        try:
            if self.callbacks.on_connected is not None:
                await self.callbacks.on_connected()
            tasks = [
                asyncio.create_task(self._pipe(reader, remote_writer)),
                asyncio.create_task(self._pipe(remote_reader, writer)),
            ]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                if task.cancelled():
                    continue
                error = task.exception()
                if error is not None:
                    raise error
        finally:
            remote_writer.close()
            try:
                await remote_writer.wait_closed()
            except (ConnectionError, OSError):
                pass

    @staticmethod
    async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        while chunk := await reader.read(65536):
            writer.write(chunk)
            await writer.drain()

    async def _notify_error(self, message: str) -> None:
        if self.callbacks.on_error is not None:
            await self.callbacks.on_error(message)
