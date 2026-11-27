from __future__ import annotations

import socket
import time

import pytest

from app.core.security import (
    is_valid_session,
    issue_session,
    resolve_public_host,
    validate_public_url,
    validate_rtmp_url,
    verify_password,
)


def public_dns(monkeypatch, address: str = "93.184.216.34") -> None:
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)


def test_session_roundtrip_and_tampering() -> None:
    secret = "s" * 40
    token = issue_session(secret)
    assert is_valid_session(token, secret)
    assert not is_valid_session(token, "x" * 40)
    assert not is_valid_session(token[:-1] + ("A" if token[-1] != "A" else "B"), secret)
    assert not is_valid_session("not-a-token", secret)
    assert not is_valid_session(None, secret)
    assert not is_valid_session("x" * 600, secret)


def test_session_expiry() -> None:
    secret = "s" * 40
    now = int(time.time())
    token = issue_session(secret, now=now - 13 * 3600)
    assert not is_valid_session(token, secret, now=now)


def test_verify_password() -> None:
    assert verify_password("correct", "correct")
    assert not verify_password("wrong", "correct")


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/live",
        "http://localhost/live",
        "http://127.0.0.1/live",
        "http://10.0.0.1/live",
        "http://192.168.1.10/live",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/live",
        "http://0.0.0.0/live",
        "https://user:pass@example.com/live",
        "https://example.com/live with space",
        "https://example.com/live\\path",
        "https://example.com:99999/live",
    ],
)
def test_validate_public_url_blocks_unsafe_targets(url: str) -> None:
    with pytest.raises(ValueError):
        validate_public_url(url)


def test_validate_public_url_allows_public_dns(monkeypatch) -> None:
    public_dns(monkeypatch)
    assert validate_public_url("https://example.com/live.m3u8") == "https://example.com/live.m3u8"


def test_validate_public_url_blocks_private_dns(monkeypatch) -> None:
    public_dns(monkeypatch, "127.0.0.1")
    with pytest.raises(ValueError):
        validate_public_url("https://evil.example/live")


def test_validate_public_url_blocks_ipv4_mapped_private(monkeypatch) -> None:
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::ffff:127.0.0.1", port, 0, 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(ValueError):
        validate_public_url("https://mapped.example/live")


def test_validate_public_url_custom_domain_policy(monkeypatch) -> None:
    public_dns(monkeypatch)
    with pytest.raises(ValueError):
        validate_public_url(
            "https://example.com/live",
            allow_custom_domains=False,
            source_hosts=("youtube.com",),
        )
    assert validate_public_url(
        "https://www.youtube.com/watch?v=1",
        allow_custom_domains=False,
        source_hosts=("youtube.com",),
    )


def test_resolve_public_host_rejects_mixed_private_answers(monkeypatch) -> None:
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(ValueError):
        resolve_public_host("mixed.example", 443)


def test_validate_rtmp_url(monkeypatch) -> None:
    public_dns(monkeypatch, "93.184.216.34")
    host, port, text = validate_rtmp_url("rtmp://push.example.com/live")
    assert host == "push.example.com"
    assert port == 1935
    assert text == "rtmp://push.example.com/live"
    host, port, _ = validate_rtmp_url("rtmps://push.example.com/live")
    assert host == "push.example.com"
    assert port == 443


@pytest.mark.parametrize(
    "url",
    [
        "http://push.example.com/live",
        "rtmp://localhost/live",
        "rtmp://127.0.0.1/live",
        "rtmp://push.example.com/live?token=1",
        "rtmp://push.example.com/live#fragment",
        "rtmp://user:pass@push.example.com/live",
        "rtmp://push.example.com/a|b",
        "rtmp://push.example.com/a[b]",
    ],
)
def test_validate_rtmp_url_rejects_unsafe(url: str) -> None:
    with pytest.raises(ValueError):
        validate_rtmp_url(url)
