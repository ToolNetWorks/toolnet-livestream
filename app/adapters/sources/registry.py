from __future__ import annotations

from app.adapters.sources.base import SourceAdapter
from app.adapters.sources.douyin import DouyinSourceAdapter
from app.adapters.sources.generic import GenericSourceAdapter
from app.adapters.sources.hls import HlsSourceAdapter
from app.adapters.sources.http_video import HttpVideoSourceAdapter
from app.adapters.sources.twitter import TwitterSourceAdapter
from app.adapters.sources.youtube import YouTubeSourceAdapter
from app.core.config import Settings
from app.core.exceptions import SourceError
from app.services.process_supervisor import ProcessSupervisor


def build_source_adapters(runner: ProcessSupervisor, settings: Settings) -> list[SourceAdapter]:
    return [
        HlsSourceAdapter(runner, settings),
        HttpVideoSourceAdapter(runner, settings),
        TwitterSourceAdapter(runner, settings),
        DouyinSourceAdapter(runner, settings),
        YouTubeSourceAdapter(runner, settings),
        GenericSourceAdapter(runner, settings),
    ]


def find_source_adapter(url: str, adapters: list[SourceAdapter]) -> SourceAdapter:
    for adapter in adapters:
        if adapter.can_handle(url):
            return adapter
    raise SourceError("Không nhận diện được nguồn. Hãy dùng X, Douyin, YouTube, HLS hoặc URL video công khai.")
