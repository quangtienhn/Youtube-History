# HA YouTube History

[Tiếng Việt](#tiếng-việt) | [English](#english)

## Tiếng Việt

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

- **Ghi theo thứ tự xem (0.6.0):** clip xem từ lượt poll trước
  (kể cả xem lại) được ghi theo đúng thứ tự xem suy từ vị trí
  trên đầu lịch sử; danh sách hôm nay theo thứ tự ghi nhận,
  cảnh báo từ khoá cũng bắn cho lượt xem lại. Giới hạn: xem lại
  khôi phục đúng thứ tự cũ không phân biệt được, clip bị đẩy
  khỏi cửa sổ depth trước lượt poll vẫn sót.
- **Chống nhiễm snapshot (0.6.0):** lượt poll mà yt-dlp trả 0 mục
  hoặc ít hơn một nửa snapshot trước (snapshot trước từ 20 mục)
  bị từ chối (`suspicious_entries`): không ghi clip, không đè
  snapshot, lượt poll tốt kế tiếp bù lại — đóng đường một lượt
  feed cụt nuốt mất clip. Clip mới đã kiểm chứng ghi đúng trên máy thật
  2026-12-25; nguyên nhân đợt clip bị nuốt trước đó chưa chứng
  minh được. Lưu ý: `history_depth` 50 nghĩa là mở hơn 50 clip giữa hai
  lượt poll (nhất là khung 150 phút) có thể sót clip bị đẩy
  khỏi cửa sổ.
- **Bảng lịch sử lần poll cuối:** panel có mục **Lịch sử yt-dlp
  lần poll cuối (15 mục đầu)** — đúng thứ tự yt-dlp trả về, kèm
  cột **Giờ poll ghi nhận**: giờ poll gần nhất đã ghi clip đó
  thành sự kiện (— nếu clip chưa từng được ghi, ví dụ clip mốc
  đầu tiên).

## Giới hạn — đọc trước khi tin số liệu

- Giờ ghi nhận là **giờ add-on lần đầu nhìn thấy clip** trong lịch sử
  (sai số tới một chu kỳ poll, mặc định 10 phút), không phải giờ bấm play.
- **Không có** số lần play chính xác, thời lượng đã xem thật, hay thiết bị
  nào đã mở clip. Xem lại được ghi thêm theo thứ tự xem (chuỗi xem lại
  khôi phục đúng thứ tự cũ có thể đếm thiếu).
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
| `poll_schedule` | (trống) | Lịch poll theo khung giờ, mỗi dòng `"HH:MM-HH:MM=số_phút"` |
| `poll_schedule_enabled` | true | Bật/tắt lịch khung giờ (tắt = poll cố định, khung vẫn giữ) |
| `history_depth` | 200 | Số mục lịch sử gần nhất lấy mỗi lần poll |
| `sensitive_alert_enabled` | true | Cảnh báo clip nhạy cảm theo từ khoá |
| `sensitive_alert_event_enabled` | true | Bắn event HA khi clip nhạy cảm |
| `sensitive_alert_notification_enabled` | true | Gửi persistent notification khi clip nhạy cảm |
| `clip_event_enabled` | false | Bắn event `youtube_history_clip` cho mọi clip ghi nhận |
| `sensitive_keywords` | 40 từ khoá mẫu | Từ khoá cảnh báo (trẻ dưới 10 tuổi), sửa trong Configuration |
| `exclude_keywords` | 5 từ khoá mẫu | Từ khoá loại trừ, khớp là không cảnh báo |

`poll_schedule` cho phép tần suất poll khác nhau theo khung giờ, ví dụ
đêm thưa, chiều tối dày để cảnh báo nhanh:

```yaml
poll_schedule:
  - "22:30-06:00=60"
  - "06:00-16:30=15"
  - "16:30-22:30=5"
```

Để trống thì poll cố định theo `poll_minutes`. Giờ không thuộc khung
nào dùng `poll_minutes`; khung được phép vắt qua nửa đêm (giờ bắt đầu
tính vào khung, giờ kết thúc không); khung chồng nhau thì khung khai
trước thắng; dòng sai định dạng bị bỏ qua và ghi log, các khung còn
lại vẫn chạy; số phút ngoài 5–1440 bị kẹp vào khoảng này kèm cảnh
báo log. Add-on thức dậy đúng mốc chuyển khung để poll ngay khi khung
mới bắt đầu. Panel hiện chu kỳ poll hiện tại và giờ lượt poll tới.

## Cảnh báo clip nhạy cảm

Clip mới có tiêu đề/kênh khớp từ khoá tiếng Việt (không phân biệt dấu)
sẽ kích hoạt event HA `youtube_history_sensitive_clip` và persistent
notification trong HA. Dùng automation trigger theo event để gửi thông
báo về điện thoại/Zalo. Chi tiết và automation mẫu: xem DOCS.md của add-on.
Cảnh báo chậm tối đa một chu kỳ poll và chỉ dựa trên tiêu đề/tên kênh.
Từ 0.7.1, từ khoá đã khớp được lưu cùng sự kiện: panel lọc được
**Chỉ clip cảnh báo**, hiện số lần khớp theo từng từ khoá, và
event/notification tắt riêng được. Bật `clip_event_enabled` để nhận
event `youtube_history_clip` cho mọi clip; phiên chuyển
`NEED_LOGIN`/hồi phục bắn event `youtube_history_session`. Panel cũng
hiện dòng sức khoẻ phiên (poll OK gần nhất, lỗi liên tiếp, tuổi
cookie, refresh gần nhất, số mục/depth, version yt-dlp — cảnh báo
khi quá 90 ngày tuổi). Từ 0.8.0 panel theo màu theme HA đang dùng
(đọc trực tiếp từ trang HA cha, sáng/tối/tuỳ chỉnh; ngoài HA dùng
nền kem/chữ navy/accent teal), khung thẻ/nút rõ nét ở cả theme
sáng và tối (0.8.1), bảng clip có cột **Thời lượng**
(m:ss hoặc h:mm:ss, từ dữ liệu đã lưu, không gọi API thêm).
Panel có nút chuyển ngôn ngữ **VI | EN** (mặc định tiếng Việt, nhớ lựa
chọn); thông báo trong HA hiển thị song ngữ Việt/Anh. Danh sách từ khoá
mẫu là tiếng Việt, hướng tới trẻ dưới 10 tuổi, sửa/thêm được trong
tab Configuration của add-on.

### Giờ xem chính xác qua My Activity: đã đóng (0.7.3)

Bản 0.7.2 từng có nút chẩn đoán đọc giờ xem từ My Activity trong
phiên đăng nhập tay. Test thật 2026-12-26: khung đăng nhập mở ra
đã đăng nhập và thấy lịch sử, nhưng bấm nút điều hướng sang My
Activity làm Google huỷ phiên (signed-out), poll sau đó trả 0
mục và guard snapshot giữ nguyên dữ liệu cũ. **Đang ở 0.7.2 thì
đừng bấm nút đó**; hãy cập nhật 0.8.1 (đã gỡ nút, sửa panel
trống nhãn của 0.7.3 và chống cache panel cũ) và đăng nhập lại tay nếu phiên đã hỏng. Hướng giờ chính xác qua My Activity
trong add-on coi như đóng; giờ ghi nhận vẫn là giờ poll.

## Bảo mật / riêng tư

- Chỉ dùng tài khoản YouTube riêng cho gia đình; bật 2FA cho tài khoản đó,
  giữ yếu tố thứ hai trên điện thoại của bạn.
- Profile trình duyệt trong add-on tương đương một phiên đăng nhập sống:
  ai vào được panel add-on (đã đăng nhập HA) là xem được thống kê và mở
  được trình duyệt đăng nhập. Cân nhắc tài khoản HA nào được quyền admin.
- Không mở port của add-on ra internet. Add-on không cần port nào ngoài
  ingress của HA.

---

## English

Home Assistant add-on that tracks **which YouTube clips were opened at
home, per day**, across TV, computer and Android phone — as long as
they all sign in to **one dedicated YouTube account** with watch
history turned on.

> Clip titles cannot be obtained from the router/DNS (YouTube traffic
> is encrypted HTTPS/QUIC). This add-on reads the **account's watch
> history** with yt-dlp (`:ythis`) every 10 minutes, compares it with
> the previous poll to detect new clips, and stores daily statistics
> (Vietnam time) in SQLite.

### Installation

1. Create a **dedicated Google/YouTube account** for family viewing
   (do not use your main Gmail). Sign in to that account on the TV,
   computer and Android devices, and enable **watch history** for it.
2. In Home Assistant: **Settings → Apps → App store → ⋮ →
   Repositories**, add this repository URL:

   ```text
   https://github.com/quangtienhn/Youtube-History
   ```

   (Replace with your own repo URL if you fork/rename it.)
3. Install the **YouTube History** add-on from the App store and click
   **Start**. The Supervisor builds the Dockerfile on the HAOS machine
   (the first build takes a few minutes because it pulls Chromium).
4. Open the **YouTube History** panel in the sidebar, click
   **Đăng nhập / Làm mới phiên** (Log in / Refresh session), sign in
   to the dedicated YouTube account in the browser frame that appears,
   then click **Xong — lưu phiên & poll thử** (Done — save session &
   test poll).
5. The first poll only sets a **baseline** (older clips are not counted
   as today). After that the add-on polls automatically every
   10 minutes (configurable, minimum 5).

Manual install (local add-on): copy the `youtube_history/` folder into
`/addons/` on the HAOS machine, reload the App store, and install it
from **Local apps**.

### How it works

- A persistent Chromium profile lives in the add-on's `/data/profile`.
  You log in manually once through a noVNC view proxied via **HA
  ingress** (you must be logged in to HA to open it; VNC binds to
  localhost inside the container only, no port is exposed to the
  LAN/internet).
- The add-on **never stores your password**. It only keeps the login
  session in the profile and exports YouTube/Google cookies to
  `/data/cookies.txt` (mode 600) for yt-dlp.
- When cookies expire, the add-on opens headless Chromium with the
  same profile to refresh them and polls again. Only if Google demands
  a login/captcha does it switch to **RE-LOGIN REQUIRED** and send one
  notification in HA.
- `backup_exclude` keeps the profile, cookies and snapshots out of HA
  backups: the login session never ends up in a backup file. After a
  restore you log in once more. The SQLite statistics are backed up.

- **Order-based recording (0.6.0):** clips watched since the
  last poll (rewatches included) are recorded in watch order
  inferred from their position at the top of the history;
  today's list is in recorded order and keyword alerts fire for
  rewatches too. Limits: order-restoring rewatches are
  indistinguishable, clips pushed beyond the depth window
  before a poll are still missed.
- **Snapshot-poisoning guard (0.6.0):** a poll where yt-dlp
  returns 0 entries, or fewer than half the previous snapshot
  (previous snapshot at least 20 entries), is rejected
  (`suspicious_entries`): nothing recorded, snapshot not
  overwritten, the next healthy poll catches up — closing the
  path where one truncated feed swallows clips. New-clip recording is
  verified on the real install (2026-12-25); the cause of the
  earlier swallowed clips is unproven. Note: `history_depth` 50
  means opening more than 50 clips between polls (especially
  a 150-minute frame) can miss clips pushed out of the window.
- **Last-poll history table:** the panel shows **yt-dlp history
  at last poll (first 15 entries)** in exactly the order yt-dlp
  returned, with a **Recorded at poll** column: the latest poll
  that recorded that clip as an event (— if never recorded, e.g.
  baseline clips).

### Limitations — read before trusting the numbers

- Recorded times are **when the add-on first saw the clip** in the
  history (off by up to one poll interval, 10 minutes by default),
  not the exact play time.
- There is **no** exact play count, watch duration, or which device
  opened a clip. Rewatches are recorded again in watch order
  (order-restoring rewatch sequences can be under-counted).
- Clips watched while not signed in to the dedicated account, with
  watch history off, or more clips than the history depth fetched per
  poll (`history_depth`, default 200 — e.g. fast Shorts scrolling)
  will be missed.
- This is an unofficial path (yt-dlp + session cookies). YouTube
  server-side changes can break the add-on until yt-dlp/the add-on is
  updated. An account used this way risks being challenged or locked
  by Google — that is why a dedicated account is required, never your
  main one.

### Configuration

| Option | Default | Meaning |
|---|---|---|
| `poll_minutes` | 10 | History poll interval (minutes, minimum 5) |
| `poll_schedule` | (empty) | Poll schedule by time of day, one `"HH:MM-HH:MM=minutes"` line per frame |
| `poll_schedule_enabled` | true | Poll schedule on/off (off = fixed interval, frames stay saved) |
| `history_depth` | 200 | Most recent history entries fetched per poll |
| `sensitive_alert_enabled` | true | Sensitive-clip keyword alerts |
| `sensitive_alert_event_enabled` | true | Fire the HA event for sensitive clips |
| `sensitive_alert_notification_enabled` | true | Send a persistent notification for sensitive clips |
| `clip_event_enabled` | false | Fire `youtube_history_clip` for every recorded clip |
| `sensitive_keywords` | 40 preset keywords | Alert keywords (children under 10), editable in Configuration |
| `exclude_keywords` | 5 preset keywords | Exclude keywords; a match suppresses the alert |

`poll_schedule` allows a different poll frequency per time-of-day
frame, e.g. sparse at night and dense in the evening for faster
alerts:

```yaml
poll_schedule:
  - "22:30-06:00=60"
  - "06:00-16:30=15"
  - "16:30-22:30=5"
```

Empty means a fixed interval from `poll_minutes`. Hours not covered
by any frame fall back to `poll_minutes`; frames may wrap past
midnight (start inclusive, end exclusive); overlapping frames: the
first listed wins; malformed lines are skipped and logged while the
other frames still work; minutes outside 5-1440 are clamped with a
log warning. The add-on wakes exactly at frame boundaries so it
polls as soon as a new frame starts. The panel shows the current
poll interval and the next scheduled poll time.

### Sensitive-clip alerts

A new clip whose title/channel matches a Vietnamese keyword
(diacritics-insensitive) fires the HA event
`youtube_history_sensitive_clip` and a persistent notification in HA.
Use an automation triggered by that event to notify your phone/Zalo.
See the add-on's DOCS.md for details and a sample automation. Alerts
lag by up to one poll interval and rely only on title/channel name.
Since 0.7.1 the matched keyword is stored with each event: the panel
can filter to **Alert clips only**, shows per-keyword match counts,
and the event/notification can be toggled separately. Enable
`clip_event_enabled` for a `youtube_history_clip` event per recorded
clip; session transitions to `NEED_LOGIN`/recovery fire
`youtube_history_session`. The panel also shows a session-health line
(last OK poll, consecutive failures, cookie age, last refresh,
entries/depth, yt-dlp version — warning past 90 days old). Since
0.8.0 the panel follows the active HA theme (read live from the HA
parent page, light/dark/custom; cream/navy/teal fallback outside
HA), with clearly framed cards/buttons in light and dark (0.8.1) and clip tables show a **Duration** column (m:ss or h:mm:ss,
from stored data, no extra API calls).
The panel has a **VI | EN** language toggle (Vietnamese by default,
choice remembered); HA notifications are shown bilingually
(Vietnamese/English). The preset keywords are Vietnamese, aimed at
children under 10, and can be edited/extended in the add-on's
Configuration tab.

### Security / privacy

- Use only a dedicated family YouTube account; enable 2FA on it and
  keep the second factor on your phone.
- The browser profile in the add-on is equivalent to a live login
  session: anyone who can open the add-on panel (logged in to HA) can
  see the statistics and open the login browser. Consider which HA
  accounts get admin rights.
- Do not expose any add-on port to the internet. The add-on needs no
  port besides HA ingress.

### Exact watch times via My Activity: closed (0.7.3)

v0.7.2 briefly had a diagnostic button reading watch times from
My Activity inside the manual-login session. Real test
2026-12-26: the login frame opened signed in with history
visible, but pressing the button navigated to My Activity and
Google invalidated the session (signed out); the next poll
returned 0 entries and the snapshot guard kept existing data.
**On 0.7.2, do not press that button**; update to 0.8.1 (button removed, the v0.7.3
blank-panel-label fix, and stale panel cache prevention) and sign in
manually again if the session broke.
Exact times via My Activity inside the add-on are closed;
recorded times remain poll times.

### v0.7.0: bản gọn, đăng nhập tay / clean release, manual login

Bản 0.7.0 bỏ hẳn phần trích xuất My Activity và đăng nhập tự
động (Google thách thức phiên tự động, kiểm chứng 2026-12-25):
không còn option email/mật khẩu/TOTP, add-on **không lưu mật
khẩu** — đăng nhập tay qua màn hình đăng nhập trong panel như
trước. Nếu đã điền mật khẩu ở bản 0.6.1, hãy xoá khỏi
Configuration. Bảng lịch sử lần poll cuối bỏ cột phân loại,
thêm cột giờ poll ghi nhận; mục lịch sử poll đã bỏ cho gọn.

v0.7.0 removes My Activity extraction and auto-login entirely
(Google challenges automated sign-in, verified 2026-12-25): no
email/password/TOTP options, the add-on **never stores a
password** — sign in manually via the panel login screen as
before. If you entered a password on v0.6.1, clear it from
Configuration. The last-poll history table drops the
classification column for a recorded-at-poll column; the poll
history section is removed.
