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
| `history_depth` | 200 | Số mục lịch sử gần nhất mỗi lần poll (10–500) |
| `sensitive_alert_enabled` | true | Bật/tắt cảnh báo từ khoá nhạy cảm |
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

### Dọn đợt ghi nhận bất thường

Nếu một lần poll ghi nhận hàng loạt clip cũ vào hôm nay (lỗi của bản
trước v0.2.1 khi tăng `history_depth`), mở panel và bấm **Dọn đợt ghi
nhận bất thường**. Add-on tìm phút hôm nay có nhiều clip được ghi nhất;
nếu từ 20 clip trở lên, hộp xác nhận hiện số lượng và giờ để bạn duyệt
trước khi xoá. Chỉ đúng đợt đó bị xoá, các clip khác giữ nguyên. Không
có đợt nào đạt ngưỡng thì add-on báo không có gì để dọn.

Panel có nút chuyển ngôn ngữ **VI | EN** ở góc trên (mặc định tiếng
Việt, nhớ lựa chọn trong trình duyệt); thông báo trong HA hiển thị
song ngữ Việt/Anh. Tên tuỳ chọn trong tab Configuration hiển thị theo
ngôn ngữ của Home Assistant (bản dịch en/vi kèm theo add-on).

Tên kênh được lấy qua YouTube oEmbed cho từng clip mới và tự bù dần cho
các clip cũ còn trống kênh (tối đa 50 clip mỗi lần poll).

### Trạng thái phiên

- **OK**: poll gần nhất thành công.
- **CẦN ĐĂNG NHẬP LẠI**: cookie/profile đã chết hoặc Google đòi xác minh.
  Add-on gửi một thông báo trong HA (không spam). Mở panel, bấm
  **Đăng nhập / Làm mới phiên**, đăng nhập lại, bấm **Xong**.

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

### Chống nhiễm snapshot + lịch sử poll (0.6.0)

Lượt poll mà yt-dlp trả 0 mục, hoặc ít hơn một nửa snapshot trước
(khi snapshot trước từ 20 mục), bị từ chối với trạng thái
`suspicious_entries`: không ghi clip, không đè snapshot tốt cuối
cùng, không đổi trạng thái phiên. Lượt poll tốt tiếp theo so với
snapshot tốt đó nên clip xem trong lúc feed hỏng vẫn được bù.
Snapshot rỗng trên đĩa được coi là chưa có mốc kèm cảnh báo log.
Mục **Lịch sử poll (10 lượt gần nhất)** trong panel hiện giờ,
trạng thái, số mục, clip mới và chi tiết từng lượt
(`/api/status` có `poll_history`), để lượt feed co hẹp/nhiễm
nhìn thấy được thay vì nuốt clip lặng lẽ.

Bối cảnh trung thực: clip mới đã kiểm chứng ghi đúng trên máy
thật 2026-12-25 15:19 (2 clip mới, 49 mục với `history_depth`
50 — 49 là bình thường ở depth này, không phải co hẹp). Đợt clip
xem gần đây bị “đã biết” mà chưa từng ghi trước đó chưa rõ
nguyên nhân; guard này đóng đường khả thi nhất (một lượt feed
rỗng/cụt đè snapshot). Lưu ý depth 50: mở hơn 50 clip giữa hai
lượt poll có thể sót clip bị đẩy khỏi cửa sổ, nhất là khung
poll 150 phút — muốn chắc hơn thì tăng `history_depth` hoặc
rút ngắn khung poll giờ trẻ xem.

### Chẩn đoán snapshot poll (0.5.8)

Mục **Lịch sử yt-dlp lần poll cuối (15 mục đầu)** trong panel hiện
đúng thứ yt-dlp trả về ở lần poll cuối (mới nhất trước), tổng số
mục, số clip đã xem và phân loại từng clip (từ 0.6.0):
**đã xem từ lượt poll trước — đã ghi**, **không đổi thứ tự**,
**mốc đầu tiên**, **không trùng — đặt lại mốc**.
Clip không xuất hiện trong danh sách nghĩa là yt-dlp không trả về
clip đó. Dữ liệu lưu trong SQLite, qua restart vẫn còn;
`/api/status` có thêm `last_snapshot_debug`. Chỉ chẩn đoán, không
đổi logic ghi nhận.

### Thử nghiệm My Activity (0.5.7)

Nút **Thử trích xuất My Activity (thử nghiệm)** trong panel là công
cụ chẩn đoán, chưa phải tính năng chính thức. Nó chạy headed trên
màn hình ảo Xvfb riêng (không VNC; RAM dùng thêm một chút trong
vài giây chạy). Chẩn đoán 2026-12-25 cho thấy phiên trong profile
Chromium chết giữa các lần mở tự động (trang YouTube-trước báo
`signed_out`) trong khi `/data/cookies.txt` vẫn poll tốt bằng
yt-dlp, nên trích xuất nay tiêm cookie đã xuất vào Chromium qua
CDP trước điều hướng đầu tiên, rồi mở YouTube history trước, chờ
vài giây cho phiên ổn định, rồi mới vào
`myactivity.google.com/product/youtube?pli=1` trong cùng phiên.
Sau trích xuất không xuất cookie đè lên `cookies.txt` ở bản này.
Mọi chế độ trình duyệt đóng êm bằng CDP `Browser.close` để
profile/cookie ghi xuống đĩa, chỉ terminate khi đóng êm thất
bại. Nếu trang YouTube-trước rơi vào
trang đăng nhập, kết quả báo `session_dead` và không mở My
Activity.
Không chạy trùng lúc đăng nhập hay làm mới cookie. Nó đọc các
lượt xem từ đầu ngày hôm qua tới nay kèm giờ xem
chính xác tới phút, và hiện số dòng + vài dòng mẫu trong panel.
**Không ghi gì vào thống kê, không có lịch tự động.** Giới hạn bảo
vệ phiên đăng nhập: chỉ chạy thủ công, một lần thử không retry,
chờ 10 phút mới chạy lại được, tối đa 90 giây, bấm nút **Tải
thêm** tối đa 3 lần (cuộn trang không tải thêm dòng), 500 dòng;
gặp trang đăng nhập/xác minh/captcha của Google là dừng ngay
và báo `challenge_detected`, không tương tác. Kiểm chứng 2026-12-25 14:57:
tiêm cookie 48 ok/0 lỗi, 26 cookie google, trang YouTube-trước
vẫn `signed_out`, My Activity vẫn trang chào, poll yt-dlp bằng
cùng `cookies.txt` vẫn OK; đăng nhập tay thì danh sách hiện
trong phiên sống. Phiên mở tự động không hồi sinh được từ
profile/cookie đã xuất. Cách dùng đúng: **Đăng nhập / Làm mới
phiên** → đăng nhập → mở
`myactivity.google.com/product/youtube` thấy danh sách → bấm
**Trích xuất My Activity trong phiên này** (điều hướng tab
hiện tại, trích xuất, quay lại YouTube history, không đóng
trình duyệt đăng nhập) → **Xong**. Nút tự động cũ chỉ là chẩn
đoán; kết quả trang chào báo `not_signed_in` kèm hướng dẫn
này. Kết quả kèm dòng chẩn đoán sâu (trang
YouTube-trước, trang cuối, số link/link xem, tiêu đề ngày, số
cookie theo domain — chỉ tên/đếm, không giá trị — cookie
phiên chính có/thiếu, trạng thái tiêm cookie + số tiêm/lỗi/bỏ/hết
hạn, trạng thái đăng nhập trang YouTube-trước,
link trang chào, User-Agent,
webdriver, chữ đầu trang khi không có danh sách, số dòng bị bỏ
theo từng lý do). Hãy chụp toàn
bộ kết quả gồm dòng chẩn đoán đó để quyết định có làm tính năng bổ sung giờ chính xác hay
không.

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
| `history_depth` | 200 | Most recent history entries per poll (10-500) |
| `sensitive_alert_enabled` | true | Enable/disable sensitive-keyword alerts |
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

### Cleaning up an abnormal batch

If one poll recorded a flood of old clips as today (the pre-v0.2.1 bug
when raising `history_depth`), open the panel and click **Dọn đợt ghi
nhận bất thường** (Clean up abnormal batch). The add-on finds the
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
50 clips per poll).

### Session status

- **OK**: the most recent poll succeeded.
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

### Snapshot-poisoning guard + poll history (0.6.0)

A poll where yt-dlp returns 0 entries, or fewer than half the
previous snapshot (when that snapshot had at least 20 entries),
is rejected as `suspicious_entries`: nothing recorded, the last
good snapshot is not overwritten, session state unchanged. The
next healthy poll diffs against that good snapshot, so clips
watched while the feed was broken are caught up. An empty
snapshot on disk is treated as no baseline with a log warning.
The panel section **Poll history (last 10 polls)** shows time,
status, entries, new clips and detail per poll (`/api/status`
gains `poll_history`), so a shrinking/poisoned feed is visible
instead of silently swallowing clips.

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

### Poll snapshot diagnostics (0.5.8)

The panel section **yt-dlp history at last poll (first 15
entries)** shows exactly what yt-dlp returned on the last poll
(newest first), total entries, watched count and per-clip
classification (since 0.6.0): **watched since last poll —
recorded**, **unchanged order**, **baseline**, **no overlap —
baseline reset**. A clip absent from the list was not
returned by yt-dlp. Stored in SQLite across restarts;
`/api/status` gains `last_snapshot_debug`. Diagnostics only, no
recording-logic change.

### My Activity experiment (0.5.7)

The panel button **Try My Activity extraction (experimental)** is a
diagnostic tool, not an official feature yet. It runs headed on a
private Xvfb display (no VNC; slightly higher RAM during the
seconds-long run). Diagnostics on 2026-12-25 showed the Chromium
profile session dies between automated launches (the
YouTube-first page reports `signed_out`) while
`/data/cookies.txt` still polls fine via yt-dlp, so extraction
now injects the exported cookies into Chromium via CDP before
the first navigation, then opens YouTube history first, waits a
few seconds for the session to settle, and navigates to
`myactivity.google.com/product/youtube?pli=1` in the same
session. Cookies are not re-exported over `cookies.txt` after
extraction in this version. Every browser mode shuts down
gracefully via CDP `Browser.close` to flush profile/cookies to
disk, terminating only if graceful close fails. If the YouTube-first landing is a
login page, the result reports `session_dead` and My Activity is
not opened. It never overlaps login or cookie refresh. It reads watches
since the start of yesterday with exact watch times to the
minute, and shows the row count plus a few sample rows in the
panel. **Nothing is written to statistics and there is no
schedule.** Session-protection limits: manual only, one attempt
with no retries, 10-minute cooldown, at most 90 seconds, at most
3 **Load more** clicks (window scroll does not append rows), 500
rows; a Google login/verification/captcha page aborts
immediately as `challenge_detected` with no interaction. Verified 2026-12-25 14:57: cookie
injection 48 ok/0 errors, 26 google cookies, YouTube-first
still `signed_out`, My Activity still the welcome shell,
yt-dlp polling with the same `cookies.txt` fine; manual
sign-in shows the list in the live session. Automated
launches cannot resurrect the session from the profile or
exported cookies. Correct flow: **Log in / Refresh session**
→ sign in → open `myactivity.google.com/product/youtube`
until the list shows → click **Extract My Activity in this
session** (navigates the current tab, extracts, returns to
YouTube history, does not stop the login browser) → **Done**.
The automated button is diagnostic only; a welcome-shell
result reports `not_signed_in` with this guidance. The result
includes a deep debug line (YouTube-first landing, final page,
link/watch-link counts, date headings, cookie counts by domain —
counts only, never values — user agent, webdriver, page-text
start when no list rendered, rows dropped by reason). Please screenshot the full
result including that debug line to decide whether an
exact-timestamp enrichment feature is worth building.

### Limitations

Recorded times are when the add-on first saw the clip (off by up to
one poll interval). There is no exact play count, watch duration, or
playback device. Rewatches are recorded again in watch order
(order-restoring rewatch sequences can be under-counted).
This is an unofficial mechanism (yt-dlp + cookies) and can break when
YouTube changes.

### v0.6.1: auto-login thủ công / manual auto-login + poll_schedule toggle

Điền `google_email`/`google_password` (và `google_totp_secret` nếu
bật xác thực 2 bước) trong Configuration — chỉ tài khoản YouTube
riêng, không Gmail chính; mật khẩu lưu trong cấu hình add-on trên
HAOS, ai có admin HA hoặc backup không mã hoá đều đọc được, không
ghi log, chỉ gửi tới trang đăng nhập Google — rồi bấm **Đăng nhập
tự động & trích xuất My Activity** trong panel. Một lần thử duy
nhất; sai mật khẩu/captcha/xác nhận điện thoại thì dừng ngay không
thử lại. Trích xuất xong add-on xuất cookie mới và poll một lượt.
Dòng My Activity chưa ghi vào thống kê ở bản này. Option
`poll_schedule_enabled` bật/tắt lịch khung giờ mà không xoá khung.

Fill `google_email`/`google_password` (and `google_totp_secret` if
2-step verification is on) in Configuration — dedicated YouTube
account only, never your main Gmail; the password is stored in the
add-on configuration on HAOS, readable by HA admins or unencrypted
backups, never logged, sent only to Google sign-in — then press
**Auto-login & extract My Activity** in the panel. One attempt
only; wrong password/captcha/phone confirmation stops immediately
with no retry. After extraction the add-on exports fresh cookies
and polls once. My Activity rows are not written to statistics in
this version. `poll_schedule_enabled` toggles the frame schedule
without deleting frames.
