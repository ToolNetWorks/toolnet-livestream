from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.adapters.destinations import tiktok as tiktok_module
from app.adapters.destinations.registry import build_destinations
from app.adapters.destinations.tiktok import TikTokDestinationAdapter
from app.adapters.destinations.youtube import YouTubeDestinationAdapter
from app.core.exceptions import DestinationError
from app.core.schemas import DestinationInput
from tests.fakes import make_destination_adapters


def test_youtube_destination_validate() -> None:
    adapter = YouTubeDestinationAdapter()
    config = adapter.validate("abcdefghij")
    assert config.url == "rtmps://a.rtmps.youtube.com/live2/abcdefghij"
    assert config.display_host == "a.rtmps.youtube.com"
    assert adapter.host_port(config) == ("a.rtmps.youtube.com", 443)


@pytest.mark.parametrize("key", ["short", "has space", "bad/key", "x" * 129])
def test_youtube_destination_rejects_bad_key(key: str) -> None:
    with pytest.raises(DestinationError):
        YouTubeDestinationAdapter().validate(key)


def test_tiktok_destination_validate(monkeypatch) -> None:
    monkeypatch.setattr(
        tiktok_module,
        "validate_rtmp_url",
        lambda value: ("push.example.com", 1935, "rtmp://push.example.com/live"),
    )
    adapter = TikTokDestinationAdapter()
    config = adapter.validate("key_123", "rtmp://push.example.com/live")
    assert config.url == "rtmp://push.example.com/live/key_123"
    assert config.display_host == "push.example.com"
    assert adapter.host_port(config) == ("push.example.com", 1935)


def test_tiktok_destination_requires_server_url() -> None:
    with pytest.raises(DestinationError):
        TikTokDestinationAdapter().validate("key_123", None)


@pytest.mark.parametrize("key", ["bad key", "bad/key", "bad?key", ""])
def test_tiktok_destination_rejects_bad_key(key: str) -> None:
    with pytest.raises(DestinationError):
        TikTokDestinationAdapter().validate(key, "rtmp://push.example.com/live")


def test_build_destinations_duplicate_platform() -> None:
    adapters = make_destination_adapters()
    with pytest.raises(DestinationError):
        build_destinations(
            [
                DestinationInput(platform="youtube", stream_key="abcdefghij"),
                DestinationInput(platform="youtube", stream_key="abcdefghik"),
            ],
            adapters,
            2,
        )


def test_build_destinations_limit_and_unknown_platform() -> None:
    adapters = make_destination_adapters()
    with pytest.raises(DestinationError):
        build_destinations(
            [
                DestinationInput(platform="youtube", stream_key="abcdefghij"),
                DestinationInput(platform="tiktok", stream_key="tiktokkey", server_url="rtmp://push.example.com/live"),
                SimpleNamespace(platform="youtube", stream_key="abcdefghij", server_url=None),
            ],
            adapters,
            2,
        )
    with pytest.raises(DestinationError):
        build_destinations([SimpleNamespace(platform="unknown", stream_key="x", server_url=None)], adapters, 2)


def test_build_destinations_returns_configs() -> None:
    adapters = make_destination_adapters()
    configs = build_destinations(
        [
            DestinationInput(platform="youtube", stream_key="abcdefghij"),
            DestinationInput(platform="tiktok", stream_key="tiktokkey", server_url="rtmp://push.example.com/live"),
        ],
        adapters,
        2,
    )
    assert [config.platform for config in configs] == ["youtube", "tiktok"]
    assert configs[0].url.endswith("abcdefghij")
    assert configs[1].url.endswith("tiktokkey")
