# Bảo mật

## Kiểm soát hiện có

- Mật khẩu admin lưu trong `.env` quyền `600`, so sánh constant-time.
- Session cookie ký HMAC-SHA256, HttpOnly, SameSite=Strict, Secure tự bật trên HTTPS.
- CSRF double-submit: cookie `toolnet_csrf` + header `X-CSRF-Token` cho mọi POST.
- Kiểm tra Origin khớp Host cho login, start, stop, inspect, validate, logout.
- CSP chặt, không inline script/style; `frame-ancestors 'none'`; `X-Frame-Options: DENY`.
- SSRF guard: chỉ http/https; chặn localhost, private, link-local, metadata, `file://`; DNS phải trả về toàn bộ IP public.
- Stream key không vào DB, không vào `/api/status`, không vào log; redaction cả URL và tham số nhạy cảm.
- Dashboard/API có `Cache-Control: no-store`.
- systemd chạy `NoNewPrivileges`, `ProtectSystem=full`, `PrivateTmp`, `ProtectKernel*`, `RestrictSUIDSGID`.

## Residual risks

1. **Key trong bộ nhớ app**: FFmpeg chỉ nhận local RTMP URL không chứa key; `LocalRelay` giữ key trong bộ nhớ tiến trình FastAPI. Key không nằm trong argv hay `/proc/<pid>/cmdline`. Root hoặc tiến trình có quyền đọc bộ nhớ app vẫn là threat model cần kiểm soát.
2. **DNS rebinding**: IP được kiểm tra lúc resolve; kẻ tấn công kiểm soát DNS có thể đổi kết quả trước khi kết nối. Với nguồn không tin cậy, dùng allowlist `TOOLNET_ALLOW_CUSTOM_DOMAINS=false` + `TOOLNET_SOURCE_HOSTS`.
3. **Nguồn công khai**: URL public không đảm bảo yt-dlp/Streamlink trích xuất được. Không vượt DRM, đăng nhập, giới hạn địa lý.
4. **TikTok**: cần quyền Live RTMP; server URL do người dùng nhập được kiểm tra DNS public nhưng vẫn là đầu ra do người vận hành chọn.
5. **Trạng thái tín hiệu**: `running` chỉ có nghĩa FFmpeg/relay đang gửi; không có xác nhận LIVE từ API YouTube/TikTok, nên dashboard không hiển thị badge LIVE cho đầu ra.
5. **Cloudflare Tunnel**: bảo vệ dashboard bằng mật khẩu mạnh; không chia sẻ URL tunnel công khai kèm quyền admin.

## Khuyến nghị

- Dùng mật khẩu admin dài, ngẫu nhiên; không dùng lại.
- Giữ `TOOLNET_BIND=127.0.0.1`; chỉ truy cập qua Cloudflare Tunnel/reverse proxy HTTPS.
- Nếu chỉ dùng nguồn cố định, đặt `TOOLNET_ALLOW_CUSTOM_DOMAINS=false` và cấu hình `TOOLNET_SOURCE_HOSTS`.
- Không gửi stream key qua chat/ảnh/log; không dán key vào issue.
- Backup `.env` và `data/` ở nơi an toàn; archive backup có quyền `600`.
- Kiểm tra `journalctl` và `logs/app.log` định kỳ; log đã redaction nhưng vẫn nên hạn chế quyền đọc.
- Chỉ phát nội dung bạn có quyền; tuân thủ bản quyền và điều khoản nền tảng.
