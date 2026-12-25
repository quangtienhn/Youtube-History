# Changelog

## 0.3.1

- Sửa lỗi sót clip mới: thuật toán diff snapshot đổi từ "tiền tố"
  sang "ranh giới" (clip đã biết sâu nhất trong lịch sử). Clip mới
  bị clip xem lại đè lên trên không còn bị bỏ sót vĩnh viễn; tăng
  `history_depth` vẫn không ghi tràn clip cũ. / Fix missed new
  clips: snapshot diff changed from prefix to boundary (deepest
  known clip). A new clip buried under a rewatched known clip is no
  longer missed forever; widening `history_depth` still does not
  flood old clips.

## 0.3.0

- Song ngữ Việt/Anh (bilingual VI/EN): panel có nút chuyển VI | EN
  (mặc định tiếng Việt, nhớ lựa chọn), thông báo HA song ngữ, tên
  tuỳ chọn trong Configuration theo ngôn ngữ HA (translations
  en/vi), README và DOCS song ngữ. / Bilingual Vietnamese/English:
  VI | EN toggle in the panel (Vietnamese by default, choice
  remembered), bilingual HA notifications, Configuration option
  names follow the HA language (en/vi translations), bilingual
  README and DOCS.

## 0.2.1

- Sửa lỗi tràn clip cũ khi tăng `history_depth`: diff snapshot đổi từ
  hiệu tập hợp sang "tiền tố" (chỉ clip mới ở đầu lịch sử, trước clip
  đã biết đầu tiên, mới được ghi nhận). Tăng/giảm depth không còn ghi
  hàng loạt clip cũ vào hôm nay; snapshot không còn điểm chung nào với
  lịch sử hiện tại thì coi như đặt lại mốc, không ghi clip nào.
- Cột Kênh: lấy tên kênh qua YouTube oEmbed (không cần cookie) thay
  cho metadata yt-dlp từng clip; tối đa 50 clip/lần poll, 5 request
  song song, tự bù cho các clip đã ghi nhận trước đó.
- Thêm nút **Dọn đợt ghi nhận bất thường** trong panel: xoá đợt clip
  hôm nay được ghi cùng một phút với số lượng từ 20 trở lên (hậu quả
  của lỗi tràn ở bản trước), có hộp xác nhận hiện số lượng/giờ trước
  khi xoá.

## 0.2.0

- Cảnh báo clip "nhạy cảm" theo từ khoá tiếng Việt (hướng tới trẻ dưới
  10 tuổi): 40 từ khoá mẫu + 5 từ khoá loại trừ, sửa/thêm trong tab
  Configuration của add-on. Khớp không phân biệt dấu trên tiêu đề + kênh.
  Khi khớp: bắn event HA `youtube_history_sensitive_clip` và gửi
  persistent notification. Tắt bằng `sensitive_alert_enabled`.
- Sửa cột Kênh trống: lấy tên kênh bằng yt-dlp cho clip mới (tối đa
  20 clip/lần poll) và tự bù kênh cho các clip đã ghi nhận trước đó.
- Thông báo kết quả poll trong panel đổi từ JSON thô sang câu tiếng Việt.
- Giới hạn cache Chromium 50MB.
- Mặc định mới: poll 10 phút (đặt được xuống 5), history_depth 200.

## 0.1.0

- Bản MVP đầu tiên.
- Đăng nhập một lần vào profile Chromium cố định qua noVNC/ingress.
- Poll lịch sử xem bằng yt-dlp `:ythis` mỗi 30 phút (cấu hình được),
  tự làm mới cookie headless khi hết hạn, báo NEED_LOGIN qua thông báo HA.
- Thống kê clip theo ngày (Asia/Saigon) trong SQLite, panel ingress
  tiếng Việt, xuất CSV/JSON.
- `backup_exclude` cho profile/cookie/snapshot.
