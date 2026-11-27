from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


def _env_float(name: str, default: float, minimum: float, maximum: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


def _env_path(name: str, default: Path) -> Path:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path


def _env_hosts(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.environ.get(name)
    if raw is None:
        return default
    values = tuple(item.strip().lower().rstrip(".") for item in raw.split(",") if item.strip())
    return values or default


@dataclass(frozen=True)
class Settings:
    admin_password: str
    session_secret: str
    cookie_secure: bool = False
    trust_proxy: bool = True
    allow_custom_domains: bool = True
    source_hosts: tuple[str, ...] = (
        "x.com",
        "twitter.com",
        "youtube.com",
        "youtu.be",
        "douyin.com",
    )
    bind: str = "127.0.0.1"
    port: int = 8787
    data_dir: Path = PROJECT_ROOT / "data"
    log_dir: Path = PROJECT_ROOT / "logs"
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    ytdlp_module: str = "yt_dlp"
    streamlink_module: str = "streamlink"
    max_sessions: int = 1
    max_destinations: int = 2
    resolve_timeout: float = 90.0
    probe_timeout: float = 45.0
    stop_grace: float = 8.0
    dry_run_timeout: float = 6.0
    ffmpeg_loglevel: str = "warning"
    max_log_lines: int = 200
    app_version: str = "2.1.0"

    @classmethod
    def from_env(cls) -> "Settings":
        password = os.environ.get("TOOLNET_ADMIN_PASSWORD", "")
        session_secret = os.environ.get("TOOLNET_SESSION_SECRET", "")
        if len(password) < 12 or len(session_secret) < 32:
            raise RuntimeError(
                "Set TOOLNET_ADMIN_PASSWORD (>=12 chars) and "
                "TOOLNET_SESSION_SECRET (>=32 chars) in .env."
            )
        return cls(
            admin_password=password,
            session_secret=session_secret,
            cookie_secure=_env_bool("TOOLNET_COOKIE_SECURE", False),
            trust_proxy=_env_bool("TOOLNET_TRUST_PROXY", True),
            allow_custom_domains=_env_bool("TOOLNET_ALLOW_CUSTOM_DOMAINS", True),
            source_hosts=_env_hosts(
                "TOOLNET_SOURCE_HOSTS",
                ("x.com", "twitter.com", "youtube.com", "youtu.be", "douyin.com"),
            ),
            bind=os.environ.get("TOOLNET_BIND", "127.0.0.1"),
            port=_env_int("TOOLNET_PORT", 8787, 1, 65535),
            data_dir=_env_path("TOOLNET_DATA_DIR", PROJECT_ROOT / "data"),
            log_dir=_env_path("TOOLNET_LOG_DIR", PROJECT_ROOT / "logs"),
            ffmpeg_bin=os.environ.get("TOOLNET_FFMPEG_BIN", shutil.which("ffmpeg") or "ffmpeg"),
            ffprobe_bin=os.environ.get("TOOLNET_FFPROBE_BIN", shutil.which("ffprobe") or "ffprobe"),
            ytdlp_module=os.environ.get("TOOLNET_YTDLP_MODULE", "yt_dlp"),
            streamlink_module=os.environ.get("TOOLNET_STREAMLINK_MODULE", "streamlink"),
            max_sessions=_env_int("TOOLNET_MAX_SESSIONS", 1, 1, 8),
            max_destinations=_env_int("TOOLNET_MAX_DESTINATIONS", 2, 1, 8),
            resolve_timeout=_env_float("TOOLNET_RESOLVE_TIMEOUT", 90.0, 10.0, 300.0),
            probe_timeout=_env_float("TOOLNET_PROBE_TIMEOUT", 45.0, 5.0, 180.0),
            stop_grace=_env_float("TOOLNET_STOP_GRACE", 8.0, 1.0, 60.0),
            dry_run_timeout=_env_float("TOOLNET_DRY_RUN_TIMEOUT", 6.0, 1.0, 30.0),
            ffmpeg_loglevel=os.environ.get("TOOLNET_FFMPEG_LOGLEVEL", "warning"),
            max_log_lines=_env_int("TOOLNET_MAX_LOG_LINES", 200, 20, 2000),
        )

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def public(self) -> dict:
        return {
            "version": self.app_version,
            "bind": self.bind,
            "port": self.port,
            "max_sessions": self.max_sessions,
            "max_destinations": self.max_destinations,
            "allow_custom_domains": self.allow_custom_domains,
            "source_hosts": list(self.source_hosts),
        }
