from __future__ import annotations

from app.core.redaction import Redactor, display_host, display_url


def test_redactor_hides_registered_secret() -> None:
    redactor = Redactor()
    redactor.add_secret("super-secret-key-123")
    text = redactor.redact("Đang dùng key super-secret-key-123 để phát")
    assert "super-secret-key-123" not in text
    assert "[ĐÃ ẨN]" in text


def test_redactor_hides_urls_and_secret_params() -> None:
    redactor = Redactor()
    text = redactor.redact("URL https://cdn.example.com/live.m3u8?token=abc và stream_key=mykey")
    assert "cdn.example.com" not in text
    assert "mykey" not in text
    assert "stream_key=[ĐÃ ẨN]" in text


def test_redactor_clear_secrets() -> None:
    redactor = Redactor()
    redactor.add_secret("abcdef123456")
    redactor.clear_secrets()
    assert "abcdef123456" in redactor.redact("abcdef123456")


def test_display_url_removes_path_query_and_credentials() -> None:
    assert display_url("https://x.com/user/status/1?secret=abc#frag") == "https://x.com/"
    assert display_url("rtmp://push.example.com/live/key") == "https://push.example.com/"
    assert display_url("not a url") == ""
    assert display_host("https://x.com/user/status/1") == "x.com"
    assert display_host("not a url") == ""
