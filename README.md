# HA YouTube History

Add-on Home Assistant thống kê **các clip YouTube đã mở trong nhà theo ngày**,
gom từ TV, máy tính và điện thoại Android — miễn là tất cả cùng đăng nhập
**một tài khoản YouTube riêng** và bật lịch sử xem.

> Tên clip không lấy được từ router/DNS (traffic YouTube mã hoá HTTPS/QUIC).
> Add-on này đọc **lịch sử xem của tài khoản** bằng yt-dlp (`:ythis`) mỗi
> 10 phút, so với lần poll trước để phát hiện clip mới, và lưu thống kê theo
> ngày (giờ Việt Nam) trong SQLite.

## Cài đặt

1. Tạo một **tài khoản Google/YouTube riêng** cho việc xem của gia đình
   (không dùng Gmail chính). Đăng nhập tài khoản đó trên TV, máy tính,
   Android và bật **lịch sử xem** (watch history) cho tài khoản.
2. Trong Home Assistant: **Settings → Apps → App store → ⋮ → Repositories**,
   thêm URL repository này:

   ```text
   https://github.com/quangtienhn/Youtube-History
   ```

   (Thay bằng URL repo thật nếu bạn fork/đổi tên.)
3. Cài add-on **YouTube History** trong App store, bấm **Start**.
   Supervisor sẽ tự build Dockerfile trên máy HAOS (lần đầu mất ít phút
   vì phải kéo Chromium).
4. Mở panel **YouTube History** ở sidebar, bấm
   **Đăng nhập / Làm mới phiên**, đăng nhập tài khoản YouTube riêng trong
   khung trình duyệt hiện ra, xong bấm **Xong — lưu phiên & poll thử**.
5. Lần poll đầu tiên chỉ làm **mốc** (không tính các clip cũ vào hôm nay).
   Từ đó add-on tự poll mỗi 10 phút (cấu hình được, tối thiểu 5).

Cài thủ công (local add-on): copy thư mục `youtube_history/` vào `/addons/`
trên máy HAOS, reload App store, cài từ mục **Local apps**.

## Cách hoạt động

- Profile Chromium cố định nằm trong `/data/profile` của add-on. Bạn đăng
  nhập tay một lần qua giao diện noVNC được proxy qua **ingress của HA**
  (phải đăng nhập HA mới mở được; VNC chỉ bind localhost trong container,
  không mở port ra LAN/internet).
- Add-on **không lưu mật khẩu**. Nó chỉ giữ phiên đăng nhập trong profile
  và xuất cookie YouTube/Google ra `/data/cookies.txt` (quyền 600) cho yt-dlp.
- Khi cookie hết hạn, add-on tự mở Chromium headless với cùng profile để
  làm mới cookie rồi poll lại. Chỉ khi Google đòi đăng nhập/captcha mới
  chuyển trạng thái **CẦN ĐĂNG NHẬP LẠI** và gửi một thông báo trong HA.
- `backup_exclude` loại profile + cookie + snapshot khỏi backup HA: phiên
  đăng nhập không lọt vào file backup. Restore xong cần đăng nhập lại một
  lần. Thống kê SQLite vẫn được backup.

## Giới hạn — đọc trước khi tin số liệu

- Giờ ghi nhận là **giờ add-on lần đầu nhìn thấy clip** trong lịch sử
  (sai số tới một chu kỳ poll, mặc định 10 phút), không phải giờ bấm play.
- **Không có** số lần play chính xác, thời lượng đã xem, hay thiết bị nào
  đã mở clip. Xem lại cùng một clip có thể không được đếm thêm.
- Clip xem khi chưa đăng nhập tài khoản riêng, tắt lịch sử xem, hoặc xem
  quá nhiều clip (Shorts lướt nhanh) vượt độ sâu lịch sử lấy mỗi lần poll
  (`history_depth`, mặc định 200) sẽ bị thiếu.
- Đây là đường không chính thức (yt-dlp + cookie phiên đăng nhập). YouTube
  đổi phía server có thể làm add-on gãy cho tới khi cập nhật yt-dlp/add-on.
  Tài khoản dùng theo cách này có rủi ro bị Google thách thức/khoá — đó là
  lý do phải dùng tài khoản riêng, không dùng tài khoản chính.

## Cấu hình

| Option | Mặc định | Ý nghĩa |
|---|---|---|
| `poll_minutes` | 10 | Chu kỳ poll lịch sử (phút, tối thiểu 5) |
| `history_depth` | 200 | Số mục lịch sử gần nhất lấy mỗi lần poll |
| `sensitive_alert_enabled` | true | Cảnh báo clip nhạy cảm theo từ khoá |
| `sensitive_keywords` | 40 từ khoá mẫu | Từ khoá cảnh báo (trẻ dưới 10 tuổi), sửa trong Configuration |
| `exclude_keywords` | 5 từ khoá mẫu | Từ khoá loại trừ, khớp là không cảnh báo |

## Cảnh báo clip nhạy cảm

Clip mới có tiêu đề/kênh khớp từ khoá tiếng Việt (không phân biệt dấu)
sẽ kích hoạt event HA `youtube_history_sensitive_clip` và persistent
notification trong HA. Dùng automation trigger theo event để gửi thông
báo về điện thoại/Zalo. Chi tiết và automation mẫu: xem DOCS.md của add-on.
Cảnh báo chậm tối đa một chu kỳ poll và chỉ dựa trên tiêu đề/tên kênh.

## Bảo mật / riêng tư

- Chỉ dùng tài khoản YouTube riêng cho gia đình; bật 2FA cho tài khoản đó,
  giữ yếu tố thứ hai trên điện thoại của bạn.
- Profile trình duyệt trong add-on tương đương một phiên đăng nhập sống:
  ai vào được panel add-on (đã đăng nhập HA) là xem được thống kê và mở
  được trình duyệt đăng nhập. Cân nhắc tài khoản HA nào được quyền admin.
- Không mở port của add-on ra internet. Add-on không cần port nào ngoài
  ingress của HA.
