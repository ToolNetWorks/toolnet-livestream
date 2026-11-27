from __future__ import annotations

import re
from urllib.parse import urlsplit

_URL_RE = re.compile(r"(?i)\b(?:https?|rtmps?|rtsp|ftp)://[^\s'\"<>]+")
_SECRET_PARAM_RE = re.compile(
    r"(?i)\b(stream[_-]?key|token|signature|sig|secret|password|key)=([^\s&,;]+)"
)


class Redactor:
    def __init__(self) -> None:
        self._secrets: set[str] = set()

    def add_secret(self, value: str | None) -> None:
        if not value:
            return
        text = str(value).strip()
        if len(text) < 4:
            return
        self._secrets.add(text)

    def clear_secrets(self) -> None:
        self._secrets.clear()

    def redact(self, message: str) -> str:
        if not message:
            return ""
        text = str(message)
        for secret in sorted(self._secrets, key=len, reverse=True):
            text = text.replace(secret, "[ĐÃ ẨN]")
        text = _URL_RE.sub("[URL ĐÃ ẨN]", text)
        text = _SECRET_PARAM_RE.sub(r"\1=[ĐÃ ẨN]", text)
        return text


def display_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower()
        if not host:
            return ""
        scheme = parsed.scheme.lower() if parsed.scheme.lower() in {"http", "https"} else "https"
        return f"{scheme}://{host}/"
    except ValueError:
        return ""


def display_host(value: str) -> str:
    try:
        return (urlsplit(value).hostname or "").lower()
    except ValueError:
        return ""
