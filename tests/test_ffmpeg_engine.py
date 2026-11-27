from __future__ import annotations

import pytest

from app.adapters.destinations.base import DestinationConfig
from app.adapters.sources.base import ResolvedSource
from app.core.exceptions import DestinationError, SourceError
from app.core.redaction import Redactor
from app.core.schemas import StreamSettingsInput
from app.services.ffmpeg_engine import FFmpegEngine
from app.services.process_supervisor import ProcessSupervisor
from tests.fakes import make_source_info


def make_engine(settings) -> FFmpegEngine:
    return FFmpegEngine(ProcessSupervisor(), settings, Redactor())


def make_source(*, is_live: bool = True, audio_url: str = "", acodec: str = "aac", vcodec: str = "h264") -> ResolvedSource:
    info = make_source_info()
    info.acodec = acodec
    info.vcodec = vcodec
    return ResolvedSource(
        url="https://cdn.example.com/live.m3u8",
        platform="hls",
        is_live=is_live,
        audio_url=audio_url,
        headers={"User-Agent": "ToolNetTest"},
        info=info,
    )


def youtube_config(key: str = "abcdefghij") -> DestinationConfig:
    return DestinationConfig(
        platform="youtube",
        label="YouTube Live",
        url=f"rtmps://a.rtmps.youtube.com/live2/{key}",
        stream_key=key,
        display_host="a.rtmps.youtube.com",
    )


def tiktok_config(key: str = "tiktokkey") -> DestinationConfig:
    return DestinationConfig(
        platform="tiktok",
        label="TikTok Live",
        url=f"rtmp://push.example.com/live/{key}",
        stream_key=key,
        server_url="rtmp://push.example.com/live",
        display_host="push.example.com",
    )


def test_single_destination_uses_flv(settings) -> None:
    destination = youtube_config()
    cmd = make_engine(settings).build_command(make_source(), [destination], StreamSettingsInput())
    assert cmd[-3:] == ["-f", "flv", destination.url]
    assert "tee" not in cmd


def test_two_destinations_use_tee(settings) -> None:
    first = youtube_config()
    second = tiktok_config()
    cmd = make_engine(settings).build_command(make_source(), [first, second], StreamSettingsInput())
    index = cmd.index("-f")
    assert cmd[index + 1] == "tee"
    spec = cmd[index + 2]
    parts = spec.split("|")
    assert len(parts) == 2
    assert parts[0] == f"[f=flv:onfail=ignore]{first.url}"
    assert parts[1] == f"[f=flv:onfail=ignore]{second.url}"


def test_copy_compatible_codecs(settings) -> None:
    cmd = make_engine(settings).build_command(make_source(), [youtube_config()], StreamSettingsInput())
    assert pair(cmd, "-c:v") == "copy"
    assert pair(cmd, "-c:a") == "copy"
    assert "libx264" not in cmd


def test_transcode_mode(settings) -> None:
    settings_input = StreamSettingsInput(video_mode="transcode", audio_mode="transcode")
    cmd = make_engine(settings).build_command(make_source(), [youtube_config()], settings_input)
    assert pair(cmd, "-c:v") == "libx264"
    assert pair(cmd, "-c:a") == "aac"
    assert "libx264" in cmd
    assert "aac" in cmd


def test_replay_uses_realtime_but_live_does_not(settings) -> None:
    engine = make_engine(settings)
    replay = engine.build_command(make_source(is_live=False), [youtube_config()], StreamSettingsInput())
    live = engine.build_command(make_source(is_live=True), [youtube_config()], StreamSettingsInput())
    assert "-re" in replay
    assert "-re" not in live
    no_realtime = engine.build_command(
        make_source(is_live=False),
        [youtube_config()],
        StreamSettingsInput(replay_realtime=False),
    )
    assert "-re" not in no_realtime


def test_no_duration_limit(settings) -> None:
    cmd = make_engine(settings).build_command(make_source(), [youtube_config()], StreamSettingsInput())
    assert "-t" not in cmd
    assert "120" not in cmd


def test_separate_audio_input_and_mapping(settings) -> None:
    source = make_source(audio_url="https://cdn.example.com/audio.m4a")
    cmd = make_engine(settings).build_command(source, [youtube_config()], StreamSettingsInput())
    assert cmd.count("-i") == 2
    assert "1:a:0" in cmd
    assert "0:a:0?" not in cmd


def test_optional_audio_mapping_for_muxed_source(settings) -> None:
    cmd = make_engine(settings).build_command(make_source(), [youtube_config()], StreamSettingsInput())
    assert "0:a:0?" in cmd
    assert "1:a:0" not in cmd


def test_no_audio_source_omits_audio_options(settings) -> None:
    cmd = make_engine(settings).build_command(
        make_source(acodec=""),
        [youtube_config()],
        StreamSettingsInput(),
    )
    assert "-c:a" not in cmd
    assert "0:a:0?" not in cmd


def test_protocol_whitelist_and_headers(settings) -> None:
    cmd = make_engine(settings).build_command(make_source(), [youtube_config()], StreamSettingsInput())
    assert pair(cmd, "-protocol_whitelist") == "http,https,tcp,tls,crypto"
    assert pair(cmd, "-headers") == "User-Agent: ToolNetTest\r\n"


def test_empty_destinations_raise(settings) -> None:
    with pytest.raises(DestinationError):
        make_engine(settings).build_command(make_source(), [], StreamSettingsInput())


def test_tee_forbidden_character_raises(settings) -> None:
    bad = DestinationConfig(
        platform="youtube",
        label="YouTube Live",
        url="rtmps://a.rtmps.youtube.com/live2/a|b",
        stream_key="abcdefghij",
        display_host="a.rtmps.youtube.com",
    )
    with pytest.raises(DestinationError):
        make_engine(settings).build_command(make_source(), [youtube_config(), bad], StreamSettingsInput())


def test_copy_mode_rejects_non_h264(settings) -> None:
    with pytest.raises(SourceError):
        make_engine(settings).build_command(
            make_source(vcodec="hevc"),
            [youtube_config()],
            StreamSettingsInput(video_mode="copy"),
        )


def test_vertical_video_is_not_scaled_or_cropped(settings) -> None:
    source = make_source(vcodec="hevc")
    source.info.width = 1080
    source.info.height = 1920
    cmd = make_engine(settings).build_command(
        source,
        [youtube_config()],
        StreamSettingsInput(video_mode="transcode"),
    )
    assert "-vf" not in cmd
    assert "scale" not in cmd
    assert "crop" not in cmd
    assert "-aspect" not in cmd


def test_copy_mode_rejects_non_aac_audio(settings) -> None:
    with pytest.raises(SourceError):
        make_engine(settings).build_command(
            make_source(acodec="mp3"),
            [youtube_config()],
            StreamSettingsInput(audio_mode="copy"),
        )


def pair(cmd: list[str], flag: str) -> str | None:
    try:
        index = cmd.index(flag)
    except ValueError:
        return None
    return cmd[index + 1] if index + 1 < len(cmd) else None
