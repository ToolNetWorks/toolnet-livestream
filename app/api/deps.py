from __future__ import annotations

from fastapi import Request

from app.core.config import Settings
from app.services.source_resolver import SourceResolver
from app.services.stream_manager import StreamManager


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_manager(request: Request) -> StreamManager:
    return request.app.state.stream_manager


def get_resolver(request: Request) -> SourceResolver:
    return request.app.state.source_resolver
