from __future__ import annotations

import pytest

from app.adapters.sources.base import (
    format_duration,
    parse_fps,
    sanitize_headers,
    streamlink_info,
    ytdlp_info,
)
from app.adapters.sources.hls import HlsSourceAdapter
from app.adapters.sources.http_video import HttpVideoSourceAdapter
from app.adapters.sources.registry import build_source_adapters, find_source_adapter
from app.core.exceptions import SourceError
from app.services.process_supervisor import ProcessSupervisor


@pytest.fixture
def adapters(settings):
    return build_source_adapters(ProcessSupervisor(), settings)


@pytest.mark.parametrize(
    ("url", "platform"),
    [
        ("https://x.com/user/status/123", "twitter"),
        ("https://twitter.com/user/status/123", "twitter"),
        ("https://live.douyin.com/123456", "douyin"),
        ("https://www.youtube.com/watch?v=abc123", "youtube"),
        ("https://youtu.be/abc123", "youtube"),
        ("https://cdn.example.com/live.m3u8", "hls"),
        ("https://cdn.example.com/video.mp4", "http_video"),
        ("https://example.com/watch/123", "generic"),
    ],
)
def test_adapter_selection(url, platform, adapters) -> None:
    assert find_source_adapter(url, adapters).platform == platform


def test_unknown_scheme_is_rejected(adapters) -> None:
    with pytest.raises(SourceError):
        find_source_adapter("ftp://example.com/live", adapters)


async def test_hls_inspect_and_resolve(settings) -> None:
    adapter = HlsSourceAdapter(ProcessSupervisor(), settings)
    url = "https://cdn.example.com/live.m3u8"
    info = await adapter.inspect(url)
    assert info.platform == "hls"
    assert info.stream_url == url
    assert info.title == "cdn.example.com"
    resolved = await adapter.resolve(url, info)
    assert resolved.url == url
    assert resolved.is_live is True


async def test_http_video_inspect_and_resolve(settings) -> None:
    adapter = HttpVideoSourceAdapter(ProcessSupervisor(), settings)
    url = "https://cdn.example.com/video.mp4"
    info = await adapter.inspect(url)
    assert info.platform == "http_video"
    assert info.is_live is False
    resolved = await adapter.resolve(url, info)
    assert resolved.is_live is False


def test_ytdlp_info_parsing_and_header_sanitization() -> None:
    info = ytdlp_info(
        "https://www.youtube.com/watch?v=abc",
        "youtube",
        "YouTube Live / VOD",
        {
            "title": "Live Test",
            "is_live": True,
            "width": "1920",
            "height": "1080",
            "fps": "30000/1001",
            "vcodec": "h264",
            "acodec": "aac",
            "duration": "12.5",
            "http_headers": {
                "User-Agent": "ToolNetTest\r\nInjected: yes",
                "Referer": "https://www.youtube.com/",
                "Cookie": "secret-cookie",
                "Authorization": "Bearer secret",
            },
            "extractor_key": "Youtube",
            "id": "abc",
        },
    )
    assert info.title == "Live Test"
    assert info.live_status == "live"
    assert info.resolution == "1920×1080"
    assert round(info.fps, 2) == 29.97
    assert info.vcodec == "h264"
    assert info.acodec == "aac"
    assert info.duration == 12.5
    assert "Cookie" not in info.headers
    assert "Authorization" not in info.headers
    assert "\r" not in info.headers["User-Agent"]
    assert "\n" not in info.headers["User-Agent"]


def test_streamlink_info_parsing() -> None:
    info = streamlink_info(
        "https://live.douyin.com/1",
        "douyin",
        "Douyin Live",
        {
            "type": "hls",
            "url": "https://cdn.example.com/live.m3u8",
            "headers": {"User-Agent": "ToolNet", "Cookie": "secret"},
            "metadata": {"title": "Douyin Live", "author": "Author", "id": "1"},
        },
    )
    assert info.title == "Douyin Live"
    assert info.live_status == "live"
    assert info.stream_url == "https://cdn.example.com/live.m3u8"
    assert info.headers == {"User-Agent": "ToolNet"}


def test_sanitize_headers() -> None:
    assert sanitize_headers(None) == {}
    assert sanitize_headers({"Cookie": "x", "X-Test": "y"}) == {}
    assert sanitize_headers({"User-Agent": "  a\nb  "}) == {"User-Agent": "ab"}


def test_parse_fps_and_duration() -> None:
    assert parse_fps("30000/1001") == pytest.approx(29.97002997)
    assert parse_fps("0/0") is None
    assert parse_fps("bad") is None
    assert format_duration(None) == "—"
    assert format_duration(3661.9) == "01:01:01"
    assert format_duration(-1) == "00:00:00"
