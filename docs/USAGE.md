# Hướng dẫn sử dụng

## Đăng nhập

Mở dashboard, nhập mật khẩu quản trị trong `.env`. Phiên có hiệu lực 12 giờ. Nút **Đăng xuất** xóa session và CSRF cookie.

## Nguồn được hỗ trợ

- X / Twitter: link livestream, broadcast hoặc video công khai.
- Douyin: link `live.douyin.com/...` hoặc link rút gọn `v.douyin.com/...`, xử lý qua Streamlink.
- YouTube: link live hoặc video công khai, xử lý qua yt-dlp.
- HLS: URL kết thúc `.m3u8`.
- HTTP video: `.mp4`, `.m4v`, `.webm`, `.mov`, `.mkv`, `.flv`.
- Generic: URL công khai khác mà yt-dlp hoặc Streamlink hỗ trợ.

Không dùng nguồn DRM, nội dung riêng tư, nội dung cần vượt đăng nhập/giới hạn truy cập. Chỉ phát lại khi bạn có quyền.

## Kiểm tra nguồn

1. Dán URL vào ô nguồn.
2. Bấm **Kiểm tra nguồn**.
3. Xem nền tảng, tiêu đề, live/replay, độ phân giải, FPS, codec video/audio.

Kiểm tra nguồn chỉ đọc metadata; chưa kết nối đầu ra và chưa phát.

## YouTube

1. Tạo sự kiện live trong YouTube Studio.
2. Lấy **Stream Key**.
3. Chọn YouTube, dán key.
4. Có thể bấm **Kiểm tra** để dry-run TCP tới `a.rtmps.youtube.com:443` (không gửi key, không phát thử).

Ứng dụng không bật live thay bạn. Hãy bật tự động bắt đầu trong Studio hoặc bấm **Phát trực tiếp** khi phiên đã chạy.

## TikTok

TikTok chỉ hoạt động khi tài khoản đã được cấp quyền Live RTMP.

1. Lấy **Server URL** và **Stream Key** trong công cụ Live của TikTok.
2. Chọn TikTok, nhập cả hai.
3. Bấm **Kiểm tra** để dry-run TCP tới server (không gửi key, không phát thử).

Server URL phải là `rtmp://` hoặc `rtmps://`, không chứa query/fragment. Nếu server URL đã chứa sẵn stream key, hãy tách đúng phần server và key.

## Bắt đầu

1. Chọn ít nhất một đầu ra.
2. Chọn chế độ video `auto`, `copy` hoặc `transcode`.
3. Tick xác nhận quyền sử dụng nội dung.
4. Bấm **Bắt đầu phát**.

Trạng thái chuyển `VALIDATING -> STARTING -> RUNNING`. Theo dõi thời lượng media, bitrate, speed, FPS engine, CPU/RAM, dung lượng đã ghi và log theo từng đầu ra.

## Dừng và điều khiển riêng

- Bấm **Dừng phát** và xác nhận để dừng toàn phiên. FFmpeg nhận SIGINT qua process group, sau đó SIGTERM/SIGKILL nếu cần. Không có auto-restart.
- Trong khi phiên nguồn còn chạy, bấm **Dừng riêng** trên một đầu ra để chỉ dừng YouTube hoặc TikTok.
- Bấm **Chạy lại** để khởi động lại đầu ra đó mà không restart nguồn và không làm gián đoạn đầu ra kia.
- API tương ứng: `POST /api/destinations/{youtube|tiktok}/stop` và `/start`.

Trạng thái `Đang gửi · chưa xác nhận LIVE` nghĩa là FFmpeg/local relay đang đẩy tín hiệu; dashboard **không** khẳng định nền tảng đã phát live cho khán giả.

## Lỗi thường gặp

- `Nguồn đã kết thúc hoặc chặn truy cập`: link sai, private, hết live hoặc yt-dlp/Streamlink không hỗ trợ.
- `Không phân giải được tên miền nguồn`: DNS lỗi hoặc host bị chặn.
- `Nguồn trỏ vào địa chỉ nội bộ`: SSRF guard từ chối private/localhost/metadata.
- `YouTube Stream Key không đúng định dạng`: key phải 10–128 ký tự chữ, số, `_`, `-`.
- `TikTok cần Server URL`: chưa nhập server hoặc tài khoản chưa có quyền RTMP.
- `Tất cả đầu ra đều lỗi`: kiểm tra key, server, kết nối mạng; không tự phát lại.
- `Một số đầu ra lỗi`: một nền tảng lỗi, nền tảng còn lại có thể vẫn hoàn tất.

## API tương thích

- `POST /api/start` nhận payload cũ `{source_url, stream_key, authorized}`.
- `POST /api/start` nhận payload mới `{source_url, destinations: [...], authorized}`.
- `GET /api/status` giữ các trường cũ `phase`, `elapsed_media`, `bitrate`, `speed`, `total_size`, `video`, `audio`, `logs`, `source_url` (đã sanitize).
- Mọi POST cần header `X-CSRF-Token` khớp cookie `toolnet_csrf` và Origin khớp Host.
