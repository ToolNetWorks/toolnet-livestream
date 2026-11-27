from __future__ import annotations

from app.adapters.destinations.base import DestinationAdapter, DestinationConfig
from app.adapters.destinations.tiktok import TikTokDestinationAdapter
from app.adapters.destinations.youtube import YouTubeDestinationAdapter
from app.core.exceptions import DestinationError


def build_destination_adapters() -> dict[str, DestinationAdapter]:
    adapters: list[DestinationAdapter] = [
        YouTubeDestinationAdapter(),
        TikTokDestinationAdapter(),
    ]
    return {adapter.platform: adapter for adapter in adapters}


def build_destinations(
    inputs: list,
    adapters: dict[str, DestinationAdapter],
    max_destinations: int,
) -> list[DestinationConfig]:
    if not inputs:
        raise DestinationError("Chọn ít nhất một đầu ra YouTube hoặc TikTok.")
    if len(inputs) > max_destinations:
        raise DestinationError(f"Tối đa {max_destinations} đầu ra đồng thời.")
    configs: list[DestinationConfig] = []
    seen: set[str] = set()
    for item in inputs:
        platform = str(getattr(item, "platform", "")).lower()
        if platform in seen:
            raise DestinationError("Mỗi nền tảng chỉ được chọn một lần.")
        adapter = adapters.get(platform)
        if adapter is None:
            raise DestinationError(f"Nền tảng đầu ra không được hỗ trợ: {platform}.")
        configs.append(
            adapter.validate(
                str(getattr(item, "stream_key", "")),
                getattr(item, "server_url", None),
            )
        )
        seen.add(platform)
    return configs
