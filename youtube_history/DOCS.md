# YouTube History — tài liệu add-on

Thống kê clip YouTube đã mở trong nhà theo ngày, từ lịch sử xem của một
tài khoản YouTube riêng dùng chung cho TV / máy tính / Android. Có cảnh
báo clip "nhạy cảm" theo từ khoá tiếng Việt, hướng tới trẻ dưới 10 tuổi.

## Chuẩn bị

1. Tạo tài khoản Google/YouTube riêng cho gia đình, bật 2FA.
2. Đăng nhập tài khoản đó trên mọi thiết bị xem YouTube, bật lịch sử xem.
3. Cài và Start add-on, mở panel **YouTube History** ở sidebar HA.
4. Bấm **Đăng nhập / Làm mới phiên**, đăng nhập trong khung trình duyệt,
   bấm **Xong — lưu phiên & poll thử**.

Lần poll đầu tiên là mốc: các clip đã có trong lịch sử không bị tính vào
hôm nay và không kích hoạt cảnh báo từ khoá. Các clip mở sau đó sẽ xuất
hiện trong danh sách theo ngày.

## Cấu hình

| Option | Mặc định | Ý nghĩa |
|---|---|---|
| `poll_minutes` | 10 | Chu kỳ poll lịch sử (phút, 5–1440) |
| `history_depth` | 200 | Số mục lịch sử gần nhất mỗi lần poll (10–500) |
| `sensitive_alert_enabled` | true | Bật/tắt cảnh báo từ khoá nhạy cảm |
| `sensitive_keywords` | 40 từ khoá mẫu | Danh sách từ khoá cảnh báo, sửa/thêm trong tab Configuration của add-on |
| `exclude_keywords` | 5 từ khoá mẫu | Từ khoá loại trừ: khớp là không cảnh báo |

Poll 5 hay 10 phút không phải vấn đề tải với HA/máy chủ: mỗi lần poll
chỉ là một request yt-dlp nhẹ. Giới hạn thật là mức độ Google soi phiên
đăng nhập/cookie, nên không nên poll dày hơn 5 phút. Poll càng dày thì
cảnh báo càng nhanh và càng ít sót clip khi lướt Shorts.

Đổi `history_depth` (tăng hay giảm) là an toàn từ v0.2.1: add-on chỉ ghi
nhận các clip mới ở đầu lịch sử, trước clip đã biết đầu tiên, nên các
clip cũ mới lọt vào cửa sổ lịch sử khi tăng depth không bị tính vào hôm
nay. Nếu lịch sử bị xoá hoặc add-on tắt rất lâu tới mức không còn clip
chung nào với lần poll trước, lần poll đó chỉ đặt lại mốc và không ghi
clip nào.

## Cảnh báo clip nhạy cảm

Khi một clip mới ghi nhận có tiêu đề hoặc tên kênh khớp từ khoá, add-on:

- Bắn event HA `youtube_history_sensitive_clip` với dữ liệu
  `video_id`, `title`, `channel`, `url`, `keyword`, `seen_at`.
- Gửi persistent notification trong HA (chuông thông báo) kèm tiêu đề
  clip, từ khoá khớp và link.

Khớp từ khoá không phân biệt dấu: "kinh dị", "kinh di", "KINH DỊ" đều
khớp nhau, kể cả đ/d. Từ khoá mẫu hướng tới trẻ dưới 10 tuổi (18+,
người lớn, khỏa thân, cờ bạc, ma túy, kinh dị, bạo lực, lừa đảo...);
thêm/bớt trực tiếp trong tab Configuration của add-on, lưu xong restart
add-on. `exclude_keywords` dùng để gỡ báo oan, ví dụ "ma sói" (board
game), "súng nước", "kiếm gỗ".

Automation mẫu gửi thông báo về điện thoại:

```yaml
alias: Cảnh báo clip YouTube nhạy cảm
trigger:
  - platform: event
    event_type: youtube_history_sensitive_clip
action:
  - service: notify.mobile_app_dien_thoai_cua_ban
    data:
      title: "Clip nhạy cảm vừa được mở"
      message: >
        {{ trigger.event.data.title }}
        (khớp từ khoá: {{ trigger.event.data.keyword }})
        {{ trigger.event.data.url }}
```

Thay `notify.mobile_app_dien_thoai_cua_ban` bằng service thông báo thật
của bạn (app HA trên điện thoại, Zalo bot, TTS...).

Giới hạn của cảnh báo: chậm tối đa một chu kỳ poll sau khi clip được mở,
không chặn được clip đang phát; chỉ khớp tiêu đề/tên kênh, nên tiêu đề
tiếng Anh, tiếng lóng ngoài danh sách, hoặc nội dung nhạy cảm mà tiêu đề
vô hại sẽ lọt; xem lại clip đã nằm trong snapshot gần nhất không báo lại.

## Dọn đợt ghi nhận bất thường

Nếu một lần poll ghi nhận hàng loạt clip cũ vào hôm nay (lỗi của bản
trước v0.2.1 khi tăng `history_depth`), mở panel và bấm **Dọn đợt ghi
nhận bất thường**. Add-on tìm phút hôm nay có nhiều clip được ghi nhất;
nếu từ 20 clip trở lên, hộp xác nhận hiện số lượng và giờ để bạn duyệt
trước khi xoá. Chỉ đúng đợt đó bị xoá, các clip khác giữ nguyên. Không
có đợt nào đạt ngưỡng thì add-on báo không có gì để dọn.

Tên kênh được lấy qua YouTube oEmbed cho từng clip mới và tự bù dần cho
các clip cũ còn trống kênh (tối đa 50 clip mỗi lần poll).

## Trạng thái phiên

- **OK**: poll gần nhất thành công.
- **CẦN ĐĂNG NHẬP LẠI**: cookie/profile đã chết hoặc Google đòi xác minh.
  Add-on gửi một thông báo trong HA (không spam). Mở panel, bấm
  **Đăng nhập / Làm mới phiên**, đăng nhập lại, bấm **Xong**.

## Dữ liệu & backup

- `/data/stats.db` (SQLite): sự kiện clip theo ngày — được backup cùng HA.
- `/data/profile`, `/data/cookies.txt`, `/data/snapshots`: bị loại khỏi
  backup (`backup_exclude`). Restore HA xong cần đăng nhập lại một lần;
  thống kê cũ vẫn còn.
- Cache Chromium giới hạn 50MB để profile không phình.

## Giới hạn

Giờ ghi nhận là giờ add-on lần đầu thấy clip (sai số tới một chu kỳ poll).
Không có số lần play chính xác, thời lượng xem, hay thiết bị phát.
Xem lại cùng một clip có thể không đếm thêm. Đây là cơ chế không chính
thức (yt-dlp + cookie), có thể gãy khi YouTube thay đổi.
