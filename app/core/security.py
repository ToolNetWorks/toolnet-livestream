from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import ipaddress
import secrets
import socket
import time
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

SESSION_COOKIE = "toolnet_session"
CSRF_COOKIE = "toolnet_csrf"
CSRF_HEADER = "X-CSRF-Token"
SESSION_LIFETIME_SECONDS = 12 * 3600
BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa", ".lan")
BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}


def verify_password(candidate: str, expected: str) -> bool:
    return hmac.compare_digest(candidate.encode(), expected.encode())


def issue_session(secret: str, now: int | None = None) -> str:
    expiry = (int(time.time()) if now is None else now) + SESSION_LIFETIME_SECONDS
    payload = f"{expiry}:{secrets.token_hex(16)}".encode()
    signature = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest().encode()
    return base64.urlsafe_b64encode(payload + b":" + signature).decode()


def is_valid_session(token: str | None, secret: str, now: int | None = None) -> bool:
    if not token or len(token) > 512:
        return False
    try:
        body = base64.urlsafe_b64decode(token.encode())
        payload, signature = body.rsplit(b":", 1)
        expiry_bytes, nonce = payload.split(b":", 1)
        expiry = int(expiry_bytes)
        if len(nonce) != 32 or expiry < (int(time.time()) if now is None else now):
            return False
        expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest().encode()
        return hmac.compare_digest(signature, expected)
    except (ValueError, TypeError, UnicodeError, binascii.Error):
        return False


def issue_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def verify_csrf(request: Request) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise HTTPException(status_code=403, detail="Phiên làm việc thiếu mã CSRF. Hãy đăng nhập lại.")


def require_auth(request: Request) -> None:
    settings = request.app.state.settings
    if not is_valid_session(request.cookies.get(SESSION_COOKIE), settings.session_secret):
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập.")


def is_https_request(request: Request, trust_proxy: bool = True) -> bool:
    if request.url.scheme == "https":
        return True
    if trust_proxy:
        forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        if forwarded == "https":
            return True
    return False


def verify_origin(request: Request) -> None:
    origin = request.headers.get("origin", "")
    host_header = request.headers.get("host", "")
    try:
        origin_parts = urlsplit(origin)
        if origin_parts.scheme not in {"http", "https"}:
            raise ValueError("Invalid Origin scheme")
        if origin_parts.username or origin_parts.password:
            raise ValueError("Invalid Origin credentials")
        host_parts = urlsplit("//" + host_header)
        origin_host = (origin_parts.hostname or "").lower()
        host_name = (host_parts.hostname or "").lower()
        if not origin_host or not host_name or origin_host != host_name:
            raise ValueError("Origin does not match Host")
        default_port = 443 if origin_parts.scheme == "https" else 80
        origin_port = origin_parts.port or default_port
        host_port = host_parts.port or default_port
        if origin_port != host_port:
            raise ValueError("Origin port does not match Host")
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Yêu cầu khác nguồn bị từ chối.") from exc


def _is_blocked_hostname(host: str) -> bool:
    if host in BLOCKED_HOSTNAMES:
        return True
    return any(host.endswith(suffix) for suffix in BLOCKED_HOST_SUFFIXES)


def resolve_public_host(host: str, port: int) -> list[str]:
    try:
        answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError) as exc:
        raise ValueError("Không phân giải được tên miền nguồn.") from exc
    if not answers:
        raise ValueError("Tên miền nguồn không có địa chỉ IP.")
    addresses: list[str] = []
    for item in answers:
        try:
            address = ipaddress.ip_address(item[4][0])
        except ValueError as exc:
            raise ValueError("Địa chỉ IP của nguồn không hợp lệ.") from exc
        if address.version == 6 and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_global:
            raise ValueError("Nguồn trỏ vào địa chỉ nội bộ hoặc không công khai.")
        addresses.append(str(address))
    return addresses


def host_allowed(host: str, allowed_hosts: tuple[str, ...] | list[str]) -> bool:
    normalized = host.lower().rstrip(".")
    return any(
        normalized == item or normalized.endswith("." + item)
        for item in (value.lower().rstrip(".") for value in allowed_hosts)
        if item
    )


def validate_public_url(
    value: str,
    *,
    allow_custom_domains: bool = True,
    source_hosts: tuple[str, ...] | list[str] = (),
    resolve_dns: bool = True,
) -> str:
    if not isinstance(value, str):
        raise ValueError("URL nguồn không hợp lệ.")
    text = value.strip()
    if not text or len(text) > 8192:
        raise ValueError("URL trống, quá dài hoặc có ký tự không hợp lệ.")
    if any(ord(ch) < 32 or ch.isspace() for ch in text) or "\\" in text:
        raise ValueError("URL trống, quá dài hoặc có ký tự không hợp lệ.")

    try:
        parsed = urlsplit(text)
    except ValueError as exc:
        raise ValueError("URL nguồn không hợp lệ.") from exc
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Chỉ hỗ trợ URL http/https công khai.")
    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("URL thiếu hostname hoặc chứa thông tin đăng nhập.")
    host = parsed.hostname.lower().rstrip(".")
    if not host or _is_blocked_hostname(host):
        raise ValueError("Không nhận URL nội bộ.")
    if not allow_custom_domains and not host_allowed(host, source_hosts):
        raise ValueError("Tên miền chưa được cho phép trong TOOLNET_SOURCE_HOSTS.")

    if resolve_dns:
        try:
            port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        except ValueError as exc:
            raise ValueError("Cổng trong URL không hợp lệ.") from exc
        resolve_public_host(host, port)
    return text


def validate_rtmp_url(value: str) -> tuple[str, int, str]:
    if not isinstance(value, str):
        raise ValueError("Server URL không hợp lệ.")
    text = value.strip()
    if not text or len(text) > 2048:
        raise ValueError("Server URL trống hoặc quá dài.")
    if any(ord(ch) < 32 or ch.isspace() for ch in text):
        raise ValueError("Server URL chứa ký tự không hợp lệ.")
    if any(ch in text for ch in "\\|[]"):
        raise ValueError("Server URL chứa ký tự không được phép.")
    try:
        parsed = urlsplit(text)
    except ValueError as exc:
        raise ValueError("Server URL không hợp lệ.") from exc
    scheme = parsed.scheme.lower()
    if scheme not in {"rtmp", "rtmps"}:
        raise ValueError("TikTok Server URL phải dùng giao thức rtmp:// hoặc rtmps://.")
    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Server URL thiếu hostname hoặc chứa thông tin đăng nhập.")
    if parsed.query or parsed.fragment:
        raise ValueError("Server URL không được chứa query hoặc fragment.")
    host = parsed.hostname.lower().rstrip(".")
    if not host or _is_blocked_hostname(host):
        raise ValueError("Không nhận server nội bộ.")
    try:
        port = parsed.port or (443 if scheme == "rtmps" else 1935)
    except ValueError as exc:
        raise ValueError("Cổng trong Server URL không hợp lệ.") from exc
    resolve_public_host(host, port)
    return host, port, text
