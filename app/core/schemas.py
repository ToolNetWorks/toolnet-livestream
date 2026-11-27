from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class LoginPayload(BaseModel):
    password: str = Field(min_length=1, max_length=512)


class DestinationInput(BaseModel):
    platform: Literal["youtube", "tiktok"]
    stream_key: str = Field(min_length=1, max_length=512)
    server_url: str | None = Field(default=None, max_length=2048)


class StreamSettingsInput(BaseModel):
    video_mode: Literal["auto", "copy", "transcode"] = "auto"
    audio_mode: Literal["auto", "copy", "transcode"] = "auto"
    keep_aspect: bool = True
    replay_realtime: bool = True


class StartPayload(BaseModel):
    source_url: str = Field(min_length=8, max_length=8192)
    stream_key: str | None = Field(default=None, max_length=512)
    authorized: bool
    destinations: list[DestinationInput] | None = Field(default=None, max_length=8)
    settings: StreamSettingsInput | None = None

    @model_validator(mode="after")
    def require_destination(self) -> "StartPayload":
        if self.destinations:
            return self
        if self.stream_key and self.stream_key.strip():
            return self
        raise ValueError("Chọn ít nhất một đầu ra YouTube hoặc TikTok.")


class InspectPayload(BaseModel):
    url: str = Field(min_length=8, max_length=8192)


class ValidateDestinationPayload(BaseModel):
    platform: Literal["youtube", "tiktok"]
    stream_key: str = Field(min_length=1, max_length=512)
    server_url: str | None = Field(default=None, max_length=2048)


class StopPayload(BaseModel):
    platform: str | None = Field(default=None, max_length=32)
