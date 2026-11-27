# Vận hành

## Cài đặt

```bash
cd /root/toolnet-live-restream
./setup.sh
./run.sh
```

`setup.sh` tạo `.venv`, cài dependency, tạo `data/`, `logs/`, và chỉ tạo `.env` nếu chưa có. Không ghi đè `.env` hiện tại.

## systemd

```bash
sudo ./scripts/deploy.sh
```

Script sẽ backup, dừng uvicorn cũ nếu `web.pid` trỏ đúng tiến trình trong thư mục app, cài `deploy/toolnet-restream.service`, enable và restart service, rồi chờ `/health`.

Kiểm tra:

```bash
systemctl status toolnet-restream.service
journalctl -u toolnet-restream.service -f
curl -fsS http://127.0.0.1:8787/health
curl -fsS http://127.0.0.1:8787/ready
```

## Cập nhật

1. Backup: `./scripts/backup.sh`.
2. Cập nhật code/dependency.
3. Cài dependency: `.venv/bin/pip install -r requirements.txt`.
4. Chạy kiểm tra: `./scripts/check.sh`.
5. `sudo systemctl restart toolnet-restream.service`.
6. Kiểm tra `/health`, `/ready`, dashboard và một dry-run đầu ra.

## Log

- `logs/app.log`: log ứng dụng, rotate 5 MB × 3.
- `journalctl -u toolnet-restream.service`: stdout/stderr service.
- Dashboard: log gần nhất theo phiên và theo đầu ra.
- Log không chứa stream key; URL bị thay bằng `[URL ĐÃ ẨN]`.

## Backup và rollback

```bash
./scripts/backup.sh
```

Archive mặc định nằm trong `/root/backups`, quyền `600`. Backup gồm code, `.env`, `data/`; loại trừ `.venv`, `logs`, cache.

Rollback:

```bash
sudo systemctl stop toolnet-restream.service
cd /root
tar -xzf /root/backups/toolnet-live-restream-<timestamp>.tar.gz
sudo systemctl start toolnet-restream.service
```

## Cloudflare Tunnel

Ứng dụng bind `127.0.0.1:8787`. Giữ nguyên quick tunnel hoặc named tunnel hiện có; không đổi cấu hình tunnel khi deploy web.

- Quick tunnel: kiểm tra `cloudflared.log` và `cloudflared.pid`.
- Named tunnel: kiểm tra service cloudflared riêng.
- Sau khi restart web, mở URL tunnel và kiểm tra `/health`.

Không mở trực tiếp port 8787 ra Internet. Nếu dùng HTTPS ở proxy, `TOOLNET_COOKIE_SECURE=false` vẫn an toàn vì cookie tự bật Secure khi thấy `X-Forwarded-Proto: https` và `TOOLNET_TRUST_PROXY=true`.

## Tài nguyên

- 1 phiên, tối đa 2 đầu ra.
- Mỗi đầu ra là một FFmpeg riêng; copy H.264/AAC tốn ít CPU, transcode libx264 tốn CPU hơn đáng kể.
- Theo dõi CPU/RAM trên dashboard; VPS 2 core/1.9 GB nên ưu tiên copy khi nguồn tương thích.
- Không chạy nhiều instance cùng lúc trên cùng port.

## Sự cố

- Service restart lặp: xem `journalctl -u toolnet-restream.service -n 100`; thường do thiếu `.env`, secret ngắn, thiếu ffmpeg hoặc port bận.
- Port bận: `ss -ltnp 'sport = :8787'`; dừng tiến trình cũ.
- `/ready` 503: kiểm tra ffmpeg/ffprobe, quyền ghi `data/`, `logs/`.
- Dashboard 404 JS: kiểm tra `app/web/static/js/app.js` tồn tại và service đã restart.
- Không kết nối được đầu ra: chạy `scripts/dry_run.py`, kiểm tra DNS/firewall.
- Nguồn Douyin lỗi: kiểm tra Streamlink, link còn live, có yêu cầu đăng nhập/cookie không.

## Không tự động

- Không auto-restart FFmpeg sau lỗi.
- Không resume giữa chừng.
- Có thể dừng hoặc chạy lại riêng từng đầu ra bằng `POST /api/destinations/{platform}/stop|start` trong cùng phiên nguồn.
- Không vượt DRM/giới hạn truy cập.
