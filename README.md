# ToolNet Universal Live Restream 2.1

Dashboard web một chủ sở hữu để tiếp sóng nội dung công khai từ **X/Twitter, Douyin, YouTube, HLS, HTTP video** và nguồn tương thích **yt-dlp/Streamlink** sang **YouTube RTMPS** và **TikTok RTMP/RTMPS**.

Bản 2.1 giữ tương thích API/UI cũ, dùng worker riêng cho từng đầu ra + local relay để ẩn Stream Key khỏi command line, cho phép dừng/chạy lại riêng YouTube hoặc TikTok, dashboard mới, CSRF/SSRF hardening, test và systemd.

## Tính năng

- Một phiên phát đồng thời, tối đa 2 đầu ra (YouTube + TikTok).
- Mỗi đầu ra một FFmpeg riêng qua `LocalRelay` loopback; key không nằm trong argv; dừng/chạy lại riêng từng đầu ra.
- Copy H.264/AAC khi tương thích, transcode fallback; giữ tỉ lệ khung hình; không giới hạn `-t`.
- `-re` chỉ cho replay; live không dùng.
- Dashboard: kiểm tra nguồn, dry-run đầu ra, start/stop, metadata, bitrate/speed/FPS/CPU/RAM, log theo tab.
- Auth HMAC cookie, CSRF double-submit, kiểm tra Origin, SSRF guard, CSP chặt.
- Stream key không vào DB/status/log; URL và tham số nhạy cảm được redaction.
- Lịch sử phiên SQLite không chứa key.
- `/health`, `/ready`, systemd unit, script backup/deploy/dry-run/check.

## Nguồn và đầu ra

| Loại | Hỗ trợ |
| --- | --- |
| X / Twitter | Link live, broadcast, video công khai qua yt-dlp |
| Douyin | `live.douyin.com`, `v.douyin.com` qua Streamlink |
| YouTube | Live/VOD công khai qua yt-dlp |
| HLS | URL `.m3u8` |
| HTTP video | `.mp4`, `.m4v`, `.webm`, `.mov`, `.mkv`, `.flv` |
| Generic | Nguồn công khai khác mà yt-dlp/Streamlink hỗ trợ |
| YouTube Live | RTMPS `a.rtmps.youtube.com` |
| TikTok Live | RTMP/RTMPS Server URL + Stream Key, cần quyền Live RTMP |

Không hỗ trợ DRM, nội dung riêng tư, vượt đăng nhập/giới hạn truy cập. Chỉ phát nội dung bạn có quyền.

## Cài đặt nhanh

Yêu cầu: Ubuntu/Debian, Python 3.12+, FFmpeg/FFprobe, `python3-venv`.

```bash
cd /root/toolnet-live-restream
./setup.sh
./run.sh
```

Mở `http://127.0.0.1:8787`. `setup.sh` tạo `.venv`, cài dependency, tạo `data/`, `logs/`, và chỉ tạo `.env` nếu chưa có. Mật khẩu admin in một lần; cất an toàn.

Không đổi bind thành `0.0.0.0` để mở trực tiếp ra Internet. Dùng Cloudflare Tunnel hoặc reverse proxy HTTPS.

## systemd

```bash
sudo ./scripts/deploy.sh
systemctl status toolnet-restream.service
journalctl -u toolnet-restream.service -f
```

Unit: `deploy/toolnet-restream.service`, chạy `run.sh`, port `8787`, `Restart=always`, `KillMode=control-group`.

## Kiểm tra

```bash
./scripts/check.sh
# hoặc
.venv/bin/python -m compileall -q app tests
.venv/bin/python -m pytest -q
```

Dry-run đầu ra (không gửi key, không phát thử):

```bash
.venv/bin/python scripts/dry_run.py
.venv/bin/python scripts/dry_run.py --tiktok-server 'rtmp://...'
```

## API chính

- `POST /api/login`, `POST /api/logout`, `GET /api/session`
- `GET /api/status`, `GET /api/sessions`, `GET /api/sessions/current`
- `POST /api/sources/inspect`, `GET /api/sources/adapters`
- `GET /api/destinations`, `POST /api/destinations/validate`, `POST /api/destinations/{youtube|tiktok}/start|stop`
- `POST /api/start`, `POST /api/stop` (alias `/api/sessions/start`, `/api/sessions/stop`)
- `GET /health`, `GET /ready`

Mọi POST cần `X-CSRF-Token` khớp cookie `toolnet_csrf` và `Origin` khớp `Host`.

## Cấu hình

Xem `.env.example`. Các biến chính:

- `TOOLNET_ADMIN_PASSWORD`, `TOOLNET_SESSION_SECRET` (bắt buộc).
- `TOOLNET_BIND=127.0.0.1`, `TOOLNET_PORT=8787`.
- `TOOLNET_COOKIE_SECURE=false` (tự bật Secure trên HTTPS/X-Forwarded-Proto).
- `TOOLNET_TRUST_PROXY=true`.
- `TOOLNET_ALLOW_CUSTOM_DOMAINS=true`; đặt `false` + `TOOLNET_SOURCE_HOSTS` để giới hạn nguồn.
- `TOOLNET_MAX_SESSIONS=1`, `TOOLNET_MAX_DESTINATIONS=2`.
- `TOOLNET_DATA_DIR=./data`, `TOOLNET_LOG_DIR=./logs`.

Không commit `.env`.

## Bảo mật và giới hạn

- Stream key chỉ trong bộ nhớ tiến trình app và relay; không vào DB/status/log và không nằm trong argv FFmpeg/procfs.
- DNS được kiểm tra lúc resolve; residual risk DNS rebinding.
- Có thể dừng/chạy lại riêng từng đầu ra; `running` chỉ là đang gửi, không phải LIVE đã xác nhận.
- Không auto-restart sau lỗi để tránh phát lặp.
- Không xác minh YouTube đã bật live cho khán giả; chuẩn bị event trong Studio.
- Douyin có thể cần cookie/đăng nhập; không vượt DRM.
- TikTok cần tài khoản đã được cấp quyền Live RTMP.

Chi tiết: [kiến trúc](docs/ARCHITECTURE.md), [sử dụng](docs/USAGE.md), [vận hành](docs/OPERATIONS.md), [bảo mật](docs/SECURITY.md).

## Cấu trúc

```
app/
  api/            route + auth/CSRF/Origin
  adapters/       source/destination adapters
  core/           config, schemas, security, redaction
  repositories/   SQLite session history
  services/       resolver, FFmpeg engine, manager, supervisor, monitor
  web/            dashboard HTML/CSS/JS
deploy/           systemd unit
scripts/          backup, deploy, check, dry-run
docs/             architecture, usage, operations, security
tests/            pytest suite
```
