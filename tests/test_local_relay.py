from __future__ import annotations

import asyncio
from dataclasses import replace

from app.adapters.destinations.base import DestinationConfig
from app.adapters.sources.base import ResolvedSource
from app.core.redaction import Redactor
from app.core.schemas import StreamSettingsInput
from app.services.ffmpeg_engine import FFmpegEngine
from app.services.local_relay import LocalRelay, RelayCallbacks
from app.services.process_supervisor import ProcessSupervisor
from tests.fakes import make_source_info


def youtube_config(key: str = "abcdefghij") -> DestinationConfig:
    return DestinationConfig(
        platform="youtube",
        label="YouTube Live",
        url=f"rtmps://a.rtmps.youtube.com/live2/{key}",
        stream_key=key,
        display_host="a.rtmps.youtube.com",
    )


def make_command(config: DestinationConfig) -> list[str]:
    source = ResolvedSource(
        url="https://cdn.example.com/live.m3u8",
        platform="hls",
        is_live=True,
        info=make_source_info(),
    )
    settings = type("S", (), {"ffmpeg_bin": "ffmpeg", "ffmpeg_loglevel": "warning", "max_log_lines": 200})()
    return FFmpegEngine(ProcessSupervisor(), settings, Redactor()).build_command(
        source, [config], StreamSettingsInput()
    )


def test_relay_output_hides_stream_key_from_command() -> None:
    config = replace(
        youtube_config(),
        relay_url="rtmp://127.0.0.1:45678/live",
    )
    command = make_command(config)
    assert "abcdefghij" not in " ".join(command)
    assert "a.rtmps.youtube.com" not in " ".join(command)
    assert command[-1] == "rtmp://127.0.0.1:45678/live"


async def test_relay_forwards_bytes_and_signals_connection() -> None:
    received = asyncio.Event()
    connected = asyncio.Event()

    async def echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        data = await reader.read(16)
        writer.write(data.upper())
        await writer.drain()
        received.set()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(echo, host="127.0.0.1", port=0)
    port = server.sockets[0].getsockname()[1]
    config = DestinationConfig(
        platform="tiktok",
        label="TikTok Live",
        url=f"rtmp://127.0.0.1:{port}/live/tiktokkey",
        stream_key="tiktokkey",
        display_host="127.0.0.1",
    )

    async def on_connected() -> None:
        connected.set()

    errors: list[str] = []

    async def on_error(message: str) -> None:
        errors.append(message)

    relay = LocalRelay(
        config,
        RelayCallbacks(on_connected=on_connected, on_error=on_error),
        resolver=lambda _host, _port: ["127.0.0.1"],
    )
    await relay.start()
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", relay.port)
        writer.write(b"ping")
        await writer.drain()
        assert await asyncio.wait_for(reader.read(4), timeout=2) == b"PING"
        await asyncio.wait_for(connected.wait(), timeout=2)
        await asyncio.wait_for(received.wait(), timeout=2)
        assert errors == []
        writer.close()
        await writer.wait_closed()
    finally:
        await relay.close()
        server.close()
        await server.wait_closed()


async def test_relay_reports_connection_error() -> None:
    errors: list[str] = []
    event = asyncio.Event()

    async def on_error(message: str) -> None:
        errors.append(message)
        event.set()

    config = DestinationConfig(
        platform="youtube",
        label="YouTube Live",
        url="rtmps://a.rtmps.youtube.com/live2/abcdefghij",
        stream_key="abcdefghij",
        display_host="a.rtmps.youtube.com",
    )
    relay = LocalRelay(
        config,
        RelayCallbacks(on_error=on_error),
        resolver=lambda _host, _port: (_ for _ in ()).throw(OSError("offline")),
    )
    await relay.start()
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", relay.port)
        writer.write(b"ping")
        await writer.drain()
        await asyncio.wait_for(event.wait(), timeout=2)
        assert errors and "Không chuyển tiếp" in errors[0]
        assert "abcdefghij" not in errors[0]
        writer.close()
        await writer.wait_closed()
    finally:
        await relay.close()
