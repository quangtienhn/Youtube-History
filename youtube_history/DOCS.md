# YouTube History — tài liệu add-on / add-on documentation

[Tiếng Việt](#tiếng-việt) | [English](#english)

## Tiếng Việt

Thống kê clip YouTube đã mở trong nhà theo ngày, từ lịch sử xem của một
tài khoản YouTube riêng dùng chung cho TV / máy tính / Android. Có cảnh
báo clip "nhạy cảm" theo từ khoá tiếng Việt, hướng tới trẻ dưới 10 tuổi.
Repository: https://github.com/quangtienhn/Youtube-History

### Chuẩn bị

1. Tạo tài khoản Google/YouTube riêng cho gia đình, bật 2FA.
2. Đăng nhập tài khoản đó trên mọi thiết bị xem YouTube, bật lịch sử xem.
3. Cài và Start add-on, mở panel **YouTube History** ở sidebar HA.
4. Bấm **Đăng nhập / Làm mới phiên**, đăng nhập trong khung trình duyệt,
   bấm **Xong — lưu phiên & poll thử**.

Lần poll đầu tiên là mốc: các clip đã có trong lịch sử không bị tính vào
hôm nay và không kích hoạt cảnh báo từ khoá. Các clip mở sau đó sẽ xuất
hiện trong danh sách theo ngày.

### Cấu hình

| Option | Mặc định | Ý nghĩa |
|---|---|---|
| `poll_minutes` | 10 | Chu kỳ poll lịch sử (phút, 5–1440) |
| `poll_schedule` | (trống) | Lịch poll theo khung giờ, mỗi dòng `"HH:MM-HH:MM=số_phút"` |
| `poll_schedule_enabled` | true | Bật/tắt lịch khung giờ (tắt = poll cố định theo `poll_minutes`, khung vẫn giữ) |
| `history_depth` | 200 | Số mục lịch sử gần nhất mỗi lần poll (10–500) |
| `sensitive_alert_enabled` | true | Bật/tắt cảnh báo từ khoá nhạy cảm |
| `sensitive_alert_event_enabled` | true | Bắn event HA khi clip nhạy cảm |
| `sensitive_alert_notification_enabled` | true | Gửi persistent notification khi clip nhạy cảm |
| `clip_event_enabled` | false | Bắn event `youtube_history_clip` cho mọi clip ghi nhận |
| `sensitive_keywords` | 40 từ khoá mẫu | Danh sách từ khoá cảnh báo, sửa/thêm trong tab Configuration của add-on |
| `exclude_keywords` | 5 từ khoá mẫu | Từ khoá loại trừ: khớp là không cảnh báo |

`poll_schedule` (từ v0.4.0) đặt tần suất poll riêng cho từng khung
giờ, mỗi dòng một khung dạng `"HH:MM-HH:MM=số_phút"`, ví dụ:

```yaml
poll_schedule:
  - "22:30-06:00=60"
  - "06:00-16:30=15"
  - "16:30-22:30=5"
```

Quy tắc: để trống thì poll cố định theo `poll_minutes` như trước;
giờ không thuộc khung nào dùng `poll_minutes` (nên chỉ cần khai khung
đặc biệt, ví dụ khung đêm); khung được phép vắt qua nửa đêm, giờ bắt
đầu tính vào khung còn giờ kết thúc thì không; khung chồng nhau thì
khung khai trước thắng và log có cảnh báo; dòng sai định dạng bị bỏ
qua và ghi log rõ dòng nào, các khung còn lại vẫn chạy; số phút
ngoài 5–1440 bị kẹp vào khoảng này kèm cảnh báo log. Giữa hai lần
poll, add-on không ngủ lố qua mốc chuyển khung: nó thức dậy và poll
đúng lúc khung mới bắt đầu, rồi áp dụng chu kỳ của khung mới. Poll
thủ công trong panel không làm lệch lịch tự động. Panel hiện chu kỳ
poll hiện tại và giờ lượt poll tới. Lưu ý khung poll thưa ban đêm
thì cảnh báo và giờ ghi nhận clip xem đêm cũng chậm tương ứng.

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

### Cảnh báo clip nhạy cảm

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
vô hại sẽ lọt; từ 0.6.0 xem lại cũng báo lại.


Từ 0.7.1: từ khoá đã khớp lưu vào cột `matched_keyword` của sự kiện;
panel lọc **Chỉ clip cảnh báo** và hiện số lần khớp theo từng từ
khoá để rà báo oan. `sensitive_alert_event_enabled` /
`sensitive_alert_notification_enabled` tắt riêng event hoặc
notification (mặc định cả hai bật như trước).

### Event HA (0.7.1)

- `youtube_history_sensitive_clip`: `video_id`, `title`, `channel`,
  `url`, `keyword`, `seen_at`.
- `youtube_history_clip` (chỉ khi `clip_event_enabled` bật, mặc định
  tắt): `video_id`, `title`, `channel`, `url`, `duration`,
  `matched_keyword`, `seen_at` — cho mọi clip ghi nhận, kể cả xem lại.
- `youtube_history_session`: `state` (`NEED_LOGIN` hoặc `OK`),
  `previous_state`, `detail`, `at` — chỉ bắn khi chuyển trạng thái.

Automation mẫu báo khi phiên chết:

```yaml
alias: YouTube History cần đăng nhập lại
trigger:
  - platform: event
    event_type: youtube_history_session
    event_data:
      state: NEED_LOGIN
action:
  - service: notify.mobile_app_dien_thoai_cua_ban
    data:
      title: "YouTube History cần đăng nhập lại"
      message: "{{ trigger.event.data.detail }}"
```

### Dọn đợt ghi nhận bất thường

Nếu một lần poll ghi nhận hàng loạt clip cũ vào hôm nay (lỗi của bản
trước v0.2.1 khi tăng `history_depth`), mở panel, mở mục **Nâng cao** và bấm **Dọn đợt ghi
nhận bất thường**. Add-on tìm phút hôm nay có nhiều clip được ghi nhất;
nếu từ 20 clip trở lên, hộp xác nhận hiện số lượng và giờ để bạn duyệt
trước khi xoá. Chỉ đúng đợt đó bị xoá, các clip khác giữ nguyên. Không
có đợt nào đạt ngưỡng thì add-on báo không có gì để dọn.

Panel có nút chuyển ngôn ngữ **VI | EN** ở góc trên (mặc định tiếng
Việt, nhớ lựa chọn trong trình duyệt); thông báo trong HA hiển thị
song ngữ Việt/Anh. Tên tuỳ chọn trong tab Configuration hiển thị theo
ngôn ngữ của Home Assistant (bản dịch en/vi kèm theo add-on).

Tên kênh được lấy qua YouTube oEmbed cho từng clip mới và tự bù dần cho
các clip cũ còn trống kênh (tối đa 50 clip mỗi lần poll; clip xoá/
private thử tối đa 3 lần rồi bỏ qua).

### Trạng thái phiên

- **OK**: poll gần nhất thành công.
- Panel hiện dòng sức khoẻ phiên: poll OK gần nhất, số lượt poll lỗi
  liên tiếp, tuổi file cookie, kết quả/giờ refresh cookie gần nhất, số
  mục lần poll cuối so với `history_depth`, và version yt-dlp (cảnh báo
  đỏ khi quá 90 ngày tuổi — cập nhật add-on để rebuild image).
- Từ 0.8.0 panel theo màu theme HA đang dùng, đọc trực tiếp từ trang
  HA cha (iframe ingress không thừa hưởng biến CSS của HA); ngoài HA
  dùng nền kem, thẻ trắng bo góc, chữ navy, accent teal. Khung
  thẻ/nút rõ nét ở cả theme sáng và tối (0.8.1, viền suy từ màu
  chữ của theme thay vì màu divider mờ của HA).
  Bảng clip và bảng lịch sử poll cuối có cột **Thời lượng** (m:ss /
  h:mm:ss, — khi không rõ) từ dữ liệu đã lưu, không thumbnail, không
  gọi API thêm; CSV xuất thêm cột `duration_seconds`.
- **CẦN ĐĂNG NHẬP LẠI**: cookie/profile đã chết hoặc Google đòi xác minh.
  Add-on gửi một thông báo trong HA (không spam). Mở panel, bấm
  **Đăng nhập / Làm mới phiên**, đăng nhập lại, bấm **Xong**.

### Giờ xem chính xác qua My Activity: đã đóng (0.7.3)

Bản 0.7.2 từng có nút chẩn đoán đọc giờ xem từ My Activity trong
phiên đăng nhập tay. Test thật 2026-12-26: khung đăng nhập mở ra
đã đăng nhập và thấy lịch sử, nhưng bấm nút điều hướng sang My
Activity làm Google huỷ phiên (signed-out), poll sau đó trả 0
mục và guard snapshot giữ nguyên dữ liệu cũ. **Đang ở 0.7.2 thì
đừng bấm nút đó**; hãy cập nhật 0.8.1 (đã gỡ nút, sửa panel
trống nhãn của 0.7.3 và chống cache panel cũ) và đăng nhập lại tay nếu phiên đã hỏng. Hướng giờ chính xác qua My Activity
trong add-on coi như đóng; giờ ghi nhận vẫn là giờ poll.

### Dữ liệu & backup

- `/data/stats.db` (SQLite): sự kiện clip theo ngày — được backup cùng HA.
- `/data/profile`, `/data/cookies.txt`, `/data/snapshots`: bị loại khỏi
  backup (`backup_exclude`). Restore HA xong cần đăng nhập lại một lần;
  thống kê cũ vẫn còn.
- Cache Chromium giới hạn 50MB để profile không phình.

### Ghi nhận theo thứ tự xem (0.6.0)

Clip xem từ lượt poll trước nhảy lên đầu lịch sử theo thứ tự
ngược thứ tự xem; clip không xem giữ nguyên thứ tự cũ ở dưới.
Add-on tìm điểm cắt k nhỏ nhất mà phần dưới còn hợp lệ (clip đã
biết giữ thứ tự cũ, clip lạ chỉ được ở đuôi khi tăng
`history_depth`) và ghi k clip trên đầu thành sự kiện theo đúng
thứ tự xem với giờ poll. Xem lại ghi thành sự kiện mới và cảnh
báo từ khoá nhạy cảm bắn cho cả lượt xem lại. Danh sách hôm nay
theo thứ tự ghi nhận. Sự kiện cũ giữ nguyên; không trùng lịch
sử (xoá lịch sử/đổi tài khoản) thì đặt lại mốc không ghi.

Giới hạn: thứ tự trong một khoảng poll suy từ top-k đảo ngược;
clip xem rồi bị đẩy khỏi cửa sổ depth trước lượt poll vẫn sót;
xem lại liên tiếp cùng một clip đếm một lần; chuỗi xem lại khôi
phục đúng thứ tự cũ không phân biệt được với không xem.

### Chống nhiễm snapshot (0.6.0)

Lượt poll mà yt-dlp trả 0 mục, hoặc ít hơn một nửa snapshot trước
(khi snapshot trước từ 20 mục), bị từ chối với trạng thái
`suspicious_entries`: không ghi clip, không đè snapshot tốt cuối
cùng, không đổi trạng thái phiên. Lượt poll tốt tiếp theo so với
snapshot tốt đó nên clip xem trong lúc feed hỏng vẫn được bù.
Snapshot rỗng trên đĩa được coi là chưa có mốc kèm cảnh báo log.

Bối cảnh trung thực: clip mới đã kiểm chứng ghi đúng trên máy
thật 2026-12-25 15:19 (2 clip mới, 49 mục với `history_depth`
50 — 49 là bình thường ở depth này, không phải co hẹp). Đợt clip
xem gần đây bị “đã biết” mà chưa từng ghi trước đó chưa rõ
nguyên nhân; guard này đóng đường khả thi nhất (một lượt feed
rỗng/cụt đè snapshot). Lưu ý depth 50: mở hơn 50 clip giữa hai
lượt poll có thể sót clip bị đẩy khỏi cửa sổ, nhất là khung
poll 150 phút — muốn chắc hơn thì tăng `history_depth` hoặc
rút ngắn khung poll giờ trẻ xem.

### Bảng lịch sử lần poll cuối

Mục **Lịch sử yt-dlp lần poll cuối (15 mục đầu)** trong panel hiện
đúng thứ tự yt-dlp trả về ở lần poll cuối (mới nhất trước), tổng
số mục, số clip đã xem từ lượt trước, và cột **Giờ poll ghi
nhận**: giờ poll gần nhất đã ghi clip đó thành sự kiện (clip xem
từ lượt trước hiện giờ poll này; clip xem lại đã ghi từ trước
hiện giờ poll đó; — nếu chưa từng được ghi, ví dụ clip mốc đầu
tiên). Clip không xuất hiện trong danh sách nghĩa là yt-dlp
không trả về clip đó. Dữ liệu lưu trong SQLite, qua restart vẫn
còn; `/api/status` có `last_snapshot_debug`.

### Giới hạn

Giờ ghi nhận là giờ add-on lần đầu thấy clip (sai số tới một chu kỳ poll).
Không có số lần play chính xác, thời lượng xem, hay thiết bị phát.
Xem lại được ghi lại theo thứ tự xem (chuỗi xem lại khôi phục
đúng thứ tự cũ có thể đếm thiếu). Đây là cơ chế không chính
thức (yt-dlp + cookie), có thể gãy khi YouTube thay đổi.

---

## English

Daily statistics of YouTube clips opened at home, from the watch
history of one dedicated YouTube account shared by TV / computer /
Android. Includes "sensitive clip" alerts based on Vietnamese
keywords, aimed at children under 10.
Repository: https://github.com/quangtienhn/Youtube-History

### Preparation

1. Create a dedicated family Google/YouTube account, enable 2FA.
2. Sign in to that account on every device that watches YouTube and
   turn on watch history.
3. Install and Start the add-on, open the **YouTube History** panel in
   the HA sidebar.
4. Click **Đăng nhập / Làm mới phiên** (Log in / Refresh session),
   sign in inside the browser frame, then click **Xong — lưu phiên &
   poll thử** (Done — save session & test poll).

The first poll is a baseline: clips already in the history are not
counted as today and do not trigger keyword alerts. Clips opened
afterwards appear in the per-day list.

### Configuration

| Option | Default | Meaning |
|---|---|---|
| `poll_minutes` | 10 | History poll interval (minutes, 5-1440) |
| `poll_schedule` | (empty) | Poll schedule by time of day, one `"HH:MM-HH:MM=minutes"` line per frame |
| `poll_schedule_enabled` | true | Poll schedule on/off (off = fixed `poll_minutes`, frames stay saved) |
| `history_depth` | 200 | Most recent history entries per poll (10-500) |
| `sensitive_alert_enabled` | true | Enable/disable sensitive-keyword alerts |
| `sensitive_alert_event_enabled` | true | Fire the HA event for sensitive clips |
| `sensitive_alert_notification_enabled` | true | Send a persistent notification for sensitive clips |
| `clip_event_enabled` | false | Fire `youtube_history_clip` for every recorded clip |
| `sensitive_keywords` | 40 preset keywords | Alert keyword list, edit/extend in the add-on Configuration tab |
| `exclude_keywords` | 5 preset keywords | Exclude keywords: a match suppresses the alert |

`poll_schedule` (since v0.4.0) sets a separate poll frequency per
time-of-day frame, one frame per line as `"HH:MM-HH:MM=minutes"`,
for example:

```yaml
poll_schedule:
  - "22:30-06:00=60"
  - "06:00-16:30=15"
  - "16:30-22:30=5"
```

Rules: empty keeps the fixed `poll_minutes` interval as before;
hours not covered by any frame fall back to `poll_minutes` (so you
can declare only special frames, e.g. a sparse night frame); frames
may wrap past midnight, start inclusive and end exclusive;
overlapping frames: the first listed wins, with a log warning;
malformed lines are skipped and logged by line while the other
frames still work; minutes outside 5-1440 are clamped with a log
warning. Between polls the add-on never sleeps past a frame
boundary: it wakes and polls exactly when a new frame starts, then
applies the new frame's interval. Manual polls in the panel do not
shift the automatic schedule. The panel shows the current poll
interval and the next scheduled poll time. Note that a sparse night
frame also delays alerts and recorded times for night viewing by
the same amount.

Polling every 5 or 10 minutes is not a load problem for HA/the host:
each poll is one lightweight yt-dlp request. The real limit is how
much Google scrutinises the login session/cookies, so do not poll
more often than every 5 minutes. Shorter intervals alert sooner and
miss fewer clips while scrolling Shorts.

Changing `history_depth` (up or down) is safe since v0.2.1: the
add-on only records new clips at the top of the history, before the
first already-known clip, so older clips newly entering the history
window when depth is raised are not counted as today. If the history
is cleared, or the add-on is off so long that no clip overlaps with
the previous poll, that poll only resets the baseline and records
nothing.

### Sensitive-clip alerts

When a newly recorded clip's title or channel name matches a keyword,
the add-on:

- Fires the HA event `youtube_history_sensitive_clip` with data
  `video_id`, `title`, `channel`, `url`, `keyword`, `seen_at`.
- Sends a persistent notification in HA (notification bell) with the
  clip title, matched keyword and link.

Keyword matching ignores diacritics: "kinh dị", "kinh di" and
"KINH DỊ" all match each other, including đ/d. The presets target
children under 10 (18+, người lớn, khỏa thân, cờ bạc, ma túy, kinh dị,
bạo lực, lừa đảo...); edit them directly in the add-on Configuration
tab and restart the add-on after saving. `exclude_keywords` removes
false positives, e.g. "ma sói" (the Werewolf board game), "súng nước"
(water gun), "kiếm gỗ" (wooden sword).

Sample automation that notifies your phone:

```yaml
alias: Sensitive YouTube clip alert
trigger:
  - platform: event
    event_type: youtube_history_sensitive_clip
action:
  - service: notify.mobile_app_your_phone
    data:
      title: "Sensitive clip just opened"
      message: >
        {{ trigger.event.data.title }}
        (matched keyword: {{ trigger.event.data.keyword }})
        {{ trigger.event.data.url }}
```

Replace `notify.mobile_app_your_phone` with your real notification
service (HA mobile app, Zalo bot, TTS...).

Alert limitations: delayed by up to one poll interval after the clip
is opened and cannot block a clip that is playing; matching uses only
title/channel name, so English titles, slang outside the list, or
sensitive content with an innocent title will slip through;
rewatching a clip already in the recent snapshot does not alert
again.


Since 0.7.1 the matched keyword is stored in the event's
`matched_keyword` column; the panel filters to **Alert clips only**
and shows per-keyword match counts for false-positive review.
`sensitive_alert_event_enabled` /
`sensitive_alert_notification_enabled` toggle the event and the
notification separately (both on by default, as before).

### HA events (0.7.1)

- `youtube_history_sensitive_clip`: `video_id`, `title`, `channel`,
  `url`, `keyword`, `seen_at`.
- `youtube_history_clip` (only with `clip_event_enabled`, off by
  default): `video_id`, `title`, `channel`, `url`, `duration`,
  `matched_keyword`, `seen_at` — every recorded clip, rewatches
  included.
- `youtube_history_session`: `state` (`NEED_LOGIN` or `OK`),
  `previous_state`, `detail`, `at` — transitions only.

Sample automation for a dead session:

```yaml
alias: YouTube History re-login required
trigger:
  - platform: event
    event_type: youtube_history_session
    event_data:
      state: NEED_LOGIN
action:
  - service: notify.mobile_app_your_phone
    data:
      title: "YouTube History re-login required"
      message: "{{ trigger.event.data.detail }}"
```

### Cleaning up an abnormal batch

If one poll recorded a flood of old clips as today (the pre-v0.2.1 bug
when raising `history_depth`), open the panel, expand **Advanced** and click **Clean up abnormal batch**. The add-on finds the
minute today with the most recorded clips; if it has 20 or more, a
confirmation dialog shows the count and time for you to approve
before deleting. Only that batch is deleted, other clips are kept.
If no batch reaches the threshold, the add-on reports there is
nothing to clean up.

The panel has a **VI | EN** language toggle at the top (Vietnamese by
default, choice remembered in the browser); HA notifications are
bilingual Vietnamese/English. Option names in the Configuration tab
follow the Home Assistant language (en/vi translations ship with the
add-on).

Channel names are fetched via YouTube oEmbed for each new clip and
backfilled gradually for older clips still missing a channel (up to
50 clips per poll; deleted/private clips are retried at most 3 times).

### Session status

- **OK**: the most recent poll succeeded.
- The panel shows a session-health line: last OK poll, consecutive
  failed polls, cookie file age, last cookie-refresh result/time,
  last poll entry count versus `history_depth`, and the yt-dlp
  version (red warning past 90 days old — update the add-on to
  rebuild the image).
- Since 0.8.0 the panel follows the active HA theme, read live from
  the HA parent page (the ingress iframe does not inherit HA CSS
  variables); outside HA it falls back to a cream background, white
  rounded cards, navy text and a teal accent. Card/button frames
  are clearly visible in light and dark themes (0.8.1; borders
  derive from the theme text colour, not HA's faint divider). Clip and
  last-poll history tables show a **Duration** column (m:ss /
  h:mm:ss, — when unknown) from stored data, no thumbnails, no extra
  API calls; CSV export gains a `duration_seconds` column.
- **CẦN ĐĂNG NHẬP LẠI / RE-LOGIN REQUIRED**: the cookie/profile died
  or Google demands verification. The add-on sends one notification
  in HA (no spam). Open the panel, click **Đăng nhập / Làm mới
  phiên**, log in again, click **Xong** (Done).

### Data & backup

- `/data/stats.db` (SQLite): clip events per day — backed up with HA.
- `/data/profile`, `/data/cookies.txt`, `/data/snapshots`: excluded
  from backups (`backup_exclude`). After restoring HA you log in once
  more; old statistics remain.
- Chromium cache is limited to 50MB so the profile does not grow
  unbounded.

### Order-based recording (0.6.0)

Clips watched since the last poll move to the top of the
history in reverse watch order; unwatched clips keep their
previous order below. The add-on finds the smallest split k
with a valid suffix (known clips in previous order, unknown
clips only as a tail when `history_depth` widens) and records
the top-k as events in watch order at the poll time. Rewatches
become new events and sensitive keyword alerts fire for them
too. Today's list is in recorded order. Existing events are
untouched; zero overlap (history cleared/account changed)
re-baselines with no events.

Limits: order within one poll interval is inferred from
reverse top-k; clips watched then pushed beyond the depth
window before a poll are still missed; identical adjacent
rewatches count once; an order-restoring rewatch sequence is
indistinguishable from no watch.

### Snapshot-poisoning guard (0.6.0)

A poll where yt-dlp returns 0 entries, or fewer than half the
previous snapshot (when that snapshot had at least 20 entries),
is rejected as `suspicious_entries`: nothing recorded, the last
good snapshot is not overwritten, session state unchanged. The
next healthy poll diffs against that good snapshot, so clips
watched while the feed was broken are caught up. An empty
snapshot on disk is treated as no baseline with a log warning.

Honest context: new-clip recording is verified on the real
install 2026-12-25 15:19 (2 new clips, 49 entries at
`history_depth` 50 — 49 is normal at that depth, not
shrinkage). The earlier batch of recently watched clips that
were “known” without ever being recorded has no proven cause;
this guard closes the most plausible path (one empty/truncated
feed overwriting the snapshot). Note on depth 50: opening more
than 50 clips between polls can miss clips pushed out of the
window, especially in a 150-minute poll frame — raise
`history_depth` or shorten the frame during children's
viewing hours for more margin.

### Last-poll history table

The panel section **yt-dlp history at last poll (first 15
entries)** shows exactly the order yt-dlp returned on the last
poll (newest first), total entries, watched count, and a
**Recorded at poll** column: the latest poll that recorded that
clip as an event (clips watched since the last poll show this
poll; previously recorded rewatches show that poll; — if never
recorded, e.g. baseline clips). A clip absent from the list was
not returned by yt-dlp. Stored in SQLite across restarts;
`/api/status` carries `last_snapshot_debug`.

### Limitations

Recorded times are when the add-on first saw the clip (off by up to
one poll interval). There is no exact play count, watch duration, or
playback device. Rewatches are recorded again in watch order
(order-restoring rewatch sequences can be under-counted).
This is an unofficial mechanism (yt-dlp + cookies) and can break when
YouTube changes.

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

Bản 0.7.0 bỏ hẳn trích xuất My Activity và đăng nhập tự động
(Google hiện trang thách thức với đăng nhập tự động, kiểm chứng
2026-12-25): không còn option `google_email`/`google_password`/
`google_totp_secret`, add-on không lưu mật khẩu, người dùng đăng
nhập tay qua **Đăng nhập / Làm mới phiên** như các bản trước.
Đã điền mật khẩu ở 0.6.1 thì xoá khỏi Configuration. Bảng lịch
sử lần poll cuối: bỏ cột phân loại, thêm cột giờ poll ghi nhận;
bỏ mục lịch sử poll trong panel.

v0.7.0 removes My Activity extraction and auto-login entirely
(Google shows a challenge page to automated sign-in, verified
2026-12-25): no `google_email`/`google_password`/
`google_totp_secret` options, no stored password; sign in
manually via **Log in / Refresh session** as before. Clear any
password entered on v0.6.1 from Configuration. The last-poll
history table drops classification for a recorded-at-poll
column; the panel poll-history section is removed.
