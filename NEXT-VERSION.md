# Cải tiến cho bản tiếp theo (v0.1.1+)

Ghi nhận 2026-12-25 sau khi v0.1.0 chạy thật trên HAOS N150:
build image OK, đăng nhập Google trong panel OK, poll yt-dlp OK
(95 entries, 3 clip trong ngày). Chưa kiểm chứng: cookie refresh
headless khi cookie chết.

## Đã chốt làm

- [x] Cột "Kênh" đang trống: flat-playlist từ feed history không kèm
      tên kênh. Lấy bổ sung thông tin kênh cho clip mới ghi nhận
      (cân nhắc chi phí request yt-dlp thêm cho từng clip mới).
- [x] Thông báo kết quả poll đang hiện JSON thô: đổi thành câu gọn,
      ví dụ "Poll OK, thêm 1 clip mới".
- [x] Giới hạn cache Chromium (`--disk-cache-size` khoảng 50MB)
      để profile không phình theo thời gian.
- [x] Cảnh báo clip "nhạy cảm" theo từ khoá tiếng Việt (user đề xuất
      2026-12-25):
      - Option danh sách từ khoá trong cấu hình add-on.
      - Chuẩn hoá bỏ dấu + thường hoá cả tiêu đề lẫn từ khoá
        (kể cả đ -> d) để khớp cả khi tiêu đề không dấu.
      - Khớp trên tiêu đề, và tên kênh sau khi sửa cột Kênh.
      - Khi khớp: bắn event HA `youtube_history_sensitive_clip`
        (tiêu đề, URL, từ khoá khớp, giờ thấy) qua Supervisor API
        để automation HA gửi thông báo điện thoại/Zalo/TTS tuỳ ý;
        kèm persistent notification trong HA nếu bật.
      - Lưu ý giới hạn: cảnh báo chậm tối đa một chu kỳ poll,
        không chặn được clip đang phát; tiêu đề tiếng Anh/lóng
        ngoài danh sách sẽ lọt; từ khoá ngắn dễ dương tính giả
        nên ưu tiên cụm từ và có danh sách loại trừ.

Đã làm trong v0.2.0 (2026-12-25). Mặc định poll/depth đổi thành 10 phút/200.
Cảnh báo từ khoá đã kiểm chứng thật trên HAOS (khớp "cờ bạc").

## v0.2.1 (2026-12-25, sửa lỗi chạy thật)

- [x] Lỗi tràn clip cũ khi tăng history_depth 100 -> 200 (~90 clip cũ
      ghi vào 10:10): diff đổi sang tiền tố, không còn điểm chung thì
      đặt lại mốc. Đổi depth an toàn.
- [x] Cột Kênh vẫn trống: yt-dlp metadata từng clip không ăn trên HAOS,
      chuyển sang oEmbed (author_name, không cookie), 50/poll, 5 song song.
- [x] Nút "Dọn đợt ghi nhận bất thường" xoá đợt cùng phút >= 20 clip
      hôm nay, có xác nhận số lượng/giờ.

## Cân nhắc

- [ ] Mặc định `poll_minutes=15`, `history_depth=300` để giảm nguy cơ
      sót clip khi lướt Shorts nhanh (hiện 30/100; user có thể tự
      chỉnh trong cấu hình add-on).
- [ ] Snapshot: hiện lưu mỗi poll, xoay 14 ngày (vài chục MB).
      Có thể chỉ giữ snapshot mới nhất + 1 bản/ngày.
- [ ] Gán thiết bị phát qua AdGuard Home (ghép theo thời gian).
- [ ] Sensor MQTT discovery cho dashboard/automation.
- [ ] Đưa lên GitHub public sau khi test local ổn định
      (repo `ha-youtube-history`, Supervisor build từ Dockerfile).

## v0.4.0 (2026-12-25)

- [x] `poll_schedule`: tần suất poll theo khung giờ do người dùng tự
      đặt, mỗi dòng `"HH:MM-HH:MM=số_phút"` (khung của user: đêm
      22:30–06:00=60, ngày 06:00–16:30=15, chiều tối
      16:30–22:30=5; sàn 5 phút). Trống = poll cố định; giờ không
      thuộc khung dùng `poll_minutes`; chồng khung thì khung trước
      thắng; dòng sai bị bỏ qua + log; ngủ chặn ở mốc chuyển khung;
      panel hiện chu kỳ hiện tại + giờ poll tới.
