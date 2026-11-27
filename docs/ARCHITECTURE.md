# Kiến trúc ToolNet Universal Live Restream 2.1

## Tổng quan

Ứng dụng là một FastAPI service một tiến trình, một phiên phát đồng thời, nhận nội dung công khai từ nhiều nguồn và đẩy đồng thời tới YouTube RTMPS và TikTok RTMP/RTMPS.

```
Browser -> FastAPI API + dashboard
              |
              +-- Auth/CSRF/Origin/SSRF guards
              +-- Source adapters: X, Douyin, YouTube, HLS, HTTP video, generic
              +-- SourceResolver: yt-dlp/Streamlink + ffprobe
              +-- StreamManager: state machine, logs, metrics
              +-- FFmpegEngine: one FFmpeg process, tee muxer
                        |
                        +-- YouTube RTMPS
                        +-- TikTok RTMP/RTMPS
```

## Lớp chính

- `app/core`: cấu hình, schema Pydantic, lỗi nghiệp vụ, redaction, session/CSRF/SSRF.
- `app/adapters/sources`: mỗi nguồn là một adapter có `can_handle`, `inspect`, `resolve`.
- `app/adapters/destinations`: chuẩn hóa cấu hình đầu ra và kiểm tra TCP dry-run.
- `app/services`: process supervisor, ffprobe, FFmpeg builder/runner, state manager, monitor.
- `app/api`: route mỏng, kiểm tra auth/CSRF/Origin rồi gọi service.
- `app/repositories`: lịch sử phiên SQLite, không lưu stream key.
- `app/web`: dashboard tĩnh, không có inline script/style để tương thích CSP.

## Luồng bắt đầu

1. UI gửi `POST /api/start` với `source_url`, danh sách `destinations`, `authorized`.
2. `StreamManager` khóa phiên, kiểm tra số đầu ra, dựng `DestinationConfig`.
3. `SourceResolver.inspect` nhận diện adapter và lấy metadata.
4. `SourceResolver.resolve` lấy URL luồng thực, kiểm tra SSRF lần nữa, ffprobe codec.
5. `FFmpegEngine.build_command` chọn copy/transcode và dựng một lệnh FFmpeg.
6. Mỗi đầu ra có một `DestinationWorker` với FFmpeg riêng và một `LocalRelay` loopback.
7. Log/progress được đọc bất đồng bộ, redaction trước khi đưa vào trạng thái.

## State machine

`IDLE -> VALIDATING -> STARTING -> RUNNING -> STOPPING -> STOPPED`

Các trạng thái kết thúc khác: `COMPLETED` (nguồn hết), `ERROR` (nguồn/đầu ra/lỗi nội bộ). API cũ vẫn nhận `phase` chữ thường (`idle`, `resolving`, `checking`, `streaming`, `stopping`, `completed`, `stopped`, `failed`).

Không tự restart FFmpeg sau lỗi để tránh phát lặp nội dung. Người vận hành phải bấm bắt đầu lại.

## Multi-output

- Một nguồn được inspect/resolve một lần; các worker dùng chung `ResolvedSource`.
- Mỗi đầu ra chạy một FFmpeg riêng, output tới `rtmp://127.0.0.1:<port>/live` không chứa key.
- `LocalRelay` trong tiến trình FastAPI nhận luồng loopback và chuyển tiếp tới server thật bằng TLS/SNI đúng hostname.
- Có thể dừng hoặc chạy lại riêng từng đầu ra trong cùng phiên nguồn.
- Lỗi một worker không dừng worker còn lại; nếu tất cả lỗi, phiên chuyển `ERROR`.
- Trạng thái `running` nghĩa là đang gửi luồng, **không phải LIVE đã được nền tảng xác nhận**; `signal_confirmed` luôn `false` nếu chưa có API xác nhận từ nền tảng.
- FFmpeg tee vẫn được giữ trong builder cho khả năng tương thích, nhưng không phải chế độ mặc định.

## FFmpeg

- Video H.264/AVC: copy khi chế độ `auto`/`copy`; codec khác transcode bằng libx264.
- Audio AAC: copy khi tương thích; codec khác transcode AAC 128k.
- Giữ tỉ lệ khung hình, không thêm pad/crop, không giới hạn `-t`.
- `-re` chỉ dùng cho replay khi `replay_realtime=true`.
- Input có `-rw_timeout`, `-protocol_whitelist http,https,tcp,tls,crypto`.
- Progress qua `pipe:1`; stderr được đọc song song.

## Bảo mật

- Session cookie ký HMAC, HttpOnly, SameSite=Strict; Secure tự bật khi HTTPS/X-Forwarded-Proto.
- CSRF double-submit cookie `toolnet_csrf` + header `X-CSRF-Token` cho mọi POST.
- Kiểm tra Origin khớp Host cho login và các thao tác thay đổi trạng thái.
- SSRF: chỉ http/https, chặn localhost/private/link-local/metadata/file, kiểm tra DNS trả về toàn bộ IP public.
- Stream key chỉ nằm trong bộ nhớ tiến trình FastAPI/`DestinationConfig`; không vào DB/status/log và không nằm trong argv FFmpeg.
- Dashboard dùng CSP chặt, không inline script/style.

## Giới hạn đã biết

- URL nguồn có thể chứa token và vẫn xuất hiện trong `/proc/<pid>/cmdline` của FFmpeg; không dán token vào URL nếu không cần.
- Relay là phần tử trung gian trong cùng tiến trình app: nếu app bị chiếm quyền, key trong bộ nhớ vẫn có thể bị đọc.
- DNS được kiểm tra tại thời điểm resolve; vẫn có residual risk DNS rebinding giữa lúc kiểm tra và lúc kết nối.
- Douyin/Streamlink có thể cần cookie/đăng nhập; ứng dụng không vượt DRM hoặc cơ chế hạn chế truy cập.
- TikTok yêu cầu tài khoản đã được cấp quyền Live RTMP và Server URL tương ứng.
- Không xác minh YouTube đã bật live cho khán giả; cần chuẩn bị event trong YouTube Studio.
