# Changelog

## 0.8.1

- **Khung panel rõ nét (Giao diện 1).** Bản 0.8.0 viền thẻ/nút quá
  mờ so với panel TV Guard (phản hồi kèm ảnh 2026-12-28): viền nay
  suy từ màu chữ của theme HA (color-mix) thay vì màu divider mờ,
  thẻ/nút/vạch ngăn vùng/table header viền 1.5px rõ ở cả theme
  sáng và tối, tiêu đề mục đậm hơn, nhãn nhóm in hoa giãn chữ.
  Màu vẫn theo theme HA đọc trực tiếp từ trang cha, dự phòng
  kem/navy/teal ngoài HA. Chức năng/dữ liệu/lõi poll không đổi.
  README/DOCS song ngữ rà lại: sửa dòng giới hạn tiếng Việt đã cũ
  về xem lại, cập nhật mốc phiên bản.
  / **Clearly framed panel (Giao diện 1).** v0.8.0 card/button
  borders were too faint next to the TV Guard panel (screenshot
  feedback 2026-12-28): borders now derive from the HA theme text
  colour (color-mix) instead of the faint divider colour;
  cards/buttons/zone dividers/table headers get clear 1.5px
  frames in light and dark themes, bolder section headings,
  uppercase letter-spaced group labels. Colours still follow the
  HA theme read live from the parent page, cream/navy/teal
  fallback outside HA. Functions/data/poll core unchanged.
  Bilingual README/DOCS reviewed: stale Vietnamese rewatch
  limitation fixed, version references updated.

## 0.8.0

- **Panel theo theme HA (Giao diện 1) + cột Thời lượng + version
  yt-dlp.** Màu panel đọc trực tiếp từ trang HA cha (iframe ingress
  không thừa hưởng biến CSS của HA) nên theo theme sáng/tối/tuỳ
  chỉnh đang dùng, đổi theme không cần reload; ngoài HA dùng nền
  kem, thẻ trắng viền mỏng bo góc, chữ navy, accent teal, nút viền
  + nút chính đặc. Tổng quan chia vùng có vạch ngăn, xếp dọc trên
  điện thoại, không tràn ngang 360/390/430px. Bảng clip theo ngày
  và bảng lịch sử poll cuối thêm cột **Thời lượng** (m:ss /
  h:mm:ss, — khi không rõ) từ dữ liệu đã lưu — không thumbnail,
  không gọi API thêm; CSV thêm cột `duration_seconds`. Dòng sức
  khoẻ phiên hiện version yt-dlp, cảnh báo đỏ khi quá 90 ngày tuổi
  (cập nhật add-on để rebuild image). Mô tả dài trong panel rút gọn
  còn một dòng. Lõi poll/dữ liệu không đổi.
  / **HA-themed panel (Giao diện 1) + Duration column + yt-dlp
  version.** Panel colours are read live from the HA parent page
  (the ingress iframe does not inherit HA CSS variables), so the
  panel follows the active light/dark/custom theme without a
  reload; outside HA it falls back to a cream background, white
  thin-bordered rounded cards, navy text, teal accent, outline
  buttons plus a solid primary. Overview zones with dividers stack
  on phones with no horizontal overflow at 360/390/430px. The
  clips-by-day and last-poll history tables gain a **Duration**
  column (m:ss / h:mm:ss, — when unknown) from stored data — no
  thumbnails, no extra API calls; CSV gains `duration_seconds`.
  The session-health line shows the yt-dlp version with a red
  warning past 90 days old (update the add-on to rebuild the
  image). Long panel descriptions trimmed to one line. Poll core
  and data unchanged.

## 0.7.5

- **Panel không còn bị cache cũ che mất bản mới.** Sau khi cập
  nhật 0.7.4, khung ingress của HA vẫn phục vụ HTML 0.7.3 trống
  nhãn từ cache trình duyệt; chỉ khi mở Web UI ở tab riêng và
  tắt cache mới thấy chữ (kiểm chứng 2026-12-27). Bản này phục
  vụ trang panel với `Cache-Control: no-cache, no-store,
  must-revalidate` để mỗi lần mở panel đều lấy HTML của bản
  đang chạy, kèm test chống tái diễn. API và dữ liệu không đổi.
  / **Panel no longer masked by a stale cache.** After updating
  to 0.7.4, the HA ingress frame kept serving the cached 0.7.3
  blank-label HTML; text only appeared in a separate Web UI tab
  with the browser cache disabled (verified 2026-12-27). This
  release serves the panel page with `Cache-Control: no-cache,
  no-store, must-revalidate` so every panel load fetches the
  running version's HTML, with a regression test. API and data
  are unchanged.

## 0.7.4

- **Sửa panel trống nhãn khi mở trang (lỗi của 0.7.3).** Khi gỡ nút
  chẩn đoán ở 0.7.3, đoạn khởi tạo panel bị cắt mất nên nhãn tĩnh
  song ngữ không hiện và trạng thái không tự tải cho tới khi bấm
  **Poll ngay**; reload lại trống. Bản này khôi phục khởi tạo lúc
  tải trang (`applyLanguage()` + `refreshStatus()`, tự đặt ngày
  mặc định và tải clip một lần) kèm test chống tái diễn. Poll và
  dữ liệu không bị ảnh hưởng. / **Fixed blank panel labels on page
  load (v0.7.3 regression).** Removing the diagnostic button in
  0.7.3 also cut the panel init, so static bilingual labels stayed
  blank and status did not load until **Poll now** was pressed;
  reloading blanked them again. This release restores page-load
  init (`applyLanguage()` + `refreshStatus()`, which sets the
  default date and loads clips once) with a regression test.
  Polling and data were unaffected.

## 0.7.3

- **Gỡ nút chẩn đoán My Activity của 0.7.2.** Test thật
  2026-12-26: phiên đăng nhập tay đang sống và thấy lịch sử, bấm
  nút điều hướng sang My Activity làm Google huỷ phiên
  (signed-out), poll trả 0 mục, guard snapshot giữ nguyên dữ
  liệu. Đang ở 0.7.2 đừng bấm nút đó; cập nhật bản này và đăng
  nhập lại tay nếu cần. Hướng giờ chính xác qua My Activity
  trong add-on đã đóng. Mọi tính năng 0.7.1 giữ nguyên. /
  **Removed the 0.7.2 My Activity diagnostic button.** Real test
  2026-12-26: in a live signed-in manual session with history
  visible, pressing it navigated to My Activity and Google
  invalidated the session (signed out); poll returned 0 entries
  and the snapshot guard kept existing data. On 0.7.2 do not
  press it; update and sign in manually again if needed. Exact
  times via My Activity in the add-on are closed. All v0.7.1
  features kept.

## 0.7.2

- **Thử nghiệm chẩn đoán giờ xem chính xác (không ghi DB).** Trong
  thẻ đăng nhập có mục gấp gọn với nút **Thử đọc giờ xem My
  Activity trong phiên này**: chỉ chạy khi trình duyệt đăng nhập
  đang mở và người dùng đã đăng nhập tay; add-on mở My Activity
  trong chính phiên sống đó, thử RPC nội bộ của trang cho 2 ngày
  gần nhất rồi đọc DOM dự phòng, báo cách đọc/số lượt/giờ mới
  nhất-cũ nhất/5 mẫu. Một lần thử mỗi 10 phút, timeout 90 giây,
  gặp trang chào/xác minh là dừng ngay không thử lại, không lưu
  mật khẩu, không ghi thống kê. Xong tab quay về YouTube history
  để bấm **Xong — lưu phiên & poll thử**. / **Exact watch-time
  diagnostic experiment (writes nothing).** A collapsible section
  in the login card adds **Try reading My Activity watch times in
  this session**: only while the login browser is open after manual
  sign-in; opens My Activity inside that live session, tries the
  page's own RPC for the last 2 days then DOM fallback, reports
  method/rows/newest-oldest/5 samples. One attempt per 10 minutes,
  90s timeout, Welcome/verification stops immediately with no
  retry, no stored password, no statistics written. The tab then
  returns to YouTube history for **Done — save session & test poll**.

## 0.7.1

- **Sức khoẻ phiên + lịch sử cảnh báo + event HA.** Panel hiện dòng
  sức khoẻ phiên (poll OK gần nhất, lỗi liên tiếp, tuổi cookie,
  refresh cookie gần nhất, mục/depth). Từ khoá khớp lưu vào
  `matched_keyword` (migration tự động), panel lọc **Chỉ clip cảnh
  báo** + số lần khớp theo từ khoá; tắt riêng event/notification
  cảnh báo qua `sensitive_alert_event_enabled` /
  `sensitive_alert_notification_enabled` (mặc định bật như trước).
  Event mới `youtube_history_clip` cho mọi clip (option
  `clip_event_enabled`, mặc định tắt) và `youtube_history_session`
  khi phiên chuyển `NEED_LOGIN`/hồi phục. Nút dọn đợt bất thường
  vào mục **Nâng cao**; oEmbed bù kênh thử tối đa 3 lần/clip. /
  **Session health + alert history + HA events.** Panel session-health
  line (last OK poll, consecutive failures, cookie age, last refresh,
  entries/depth). Matched keywords stored in `matched_keyword`
  (automatic migration), **Alert clips only** filter + per-keyword
  counts; alert event/notification toggle separately (both on by
  default). New `youtube_history_clip` event per recorded clip
  (`clip_event_enabled`, off by default) and `youtube_history_session`
  on `NEED_LOGIN`/recovery transitions. Cleanup button moved under
  **Advanced**; oEmbed channel backfill capped at 3 attempts per clip.

## 0.7.0

- **Bản gọn để dùng hằng ngày.** Bỏ hẳn trích xuất My Activity và
  đăng nhập tự động: kiểm chứng trên máy thật 2026-12-25, Google
  hiện trang thách thức không nhận diện được với đăng nhập tự
  động (dừng sau 77,2 giây). Không còn option
  `google_email`/`google_password`/`google_totp_secret`, không
  lưu mật khẩu — đăng nhập tay qua màn hình đăng nhập như trước;
  đã điền mật khẩu ở 0.6.1 thì xoá khỏi Configuration. Bảng
  **Lịch sử yt-dlp lần poll cuối** giữ nguyên thứ tự snapshot,
  bỏ cột **Phân loại**, thêm cột **Giờ poll ghi nhận** (giờ poll
  gần nhất đã ghi clip thành sự kiện, — nếu chưa từng ghi); bỏ
  mục **Lịch sử poll (10 lượt gần nhất)** khỏi panel và
  `poll_history` khỏi `/api/status`. Lõi poll giữ nguyên: ghi
  theo thứ tự xem kể cả xem lại, `poll_schedule` +
  `poll_schedule_enabled`, cảnh báo từ khoá, chống nhiễm
  snapshot. / **Clean daily-use release.** My Activity extraction
  and auto-login are removed entirely: verified on the real
  install 2026-12-25, Google shows an unrecognised challenge
  page to automated sign-in (stopped after 77.2s). No more
  `google_email`/`google_password`/`google_totp_secret` options,
  no stored password — manual sign-in via the login screen as
  before; clear any password entered on v0.6.1 from
  Configuration. The **yt-dlp history at last poll** table keeps
  snapshot order, drops the **Classification** column, gains a
  **Recorded at poll** column (latest poll that recorded the
  clip, — if never recorded); the panel **Poll history** section
  and `poll_history` in `/api/status` are removed. Poll core
  unchanged: order-based recording incl. rewatches,
  `poll_schedule` + `poll_schedule_enabled`, keyword alerts,
  snapshot-poisoning guard.

## 0.6.1

- **Đăng nhập tự động thủ công + trích xuất My Activity.** Tuỳ chọn
  mới `google_email` / `google_password` / `google_totp_secret`
  (schema password) cho tài khoản YouTube riêng; nút panel
  **Đăng nhập tự động & trích xuất My Activity** mở Chromium headed,
  điền form đăng nhập Google một lần duy nhất (kể cả TOTP nếu cấu
  hình), trích xuất My Activity trong phiên đó, xuất cookie mới và
  poll một lượt để phiên poll nối tiếp. Sai mật khẩu/captcha/xác
  nhận điện thoại/thách thức: dừng ngay, không thử lại. Chưa có
  lịch tự động; dòng My Activity vẫn chưa ghi vào thống kê.
  Cảnh báo: chỉ dùng tài khoản riêng, mật khẩu lưu trong cấu hình
  add-on trên HAOS, ai có admin HA/backup không mã hoá đều đọc
  được; không ghi log, chỉ gửi tới trang đăng nhập Google. /
  **Manual auto-login + My Activity extraction.** New
  `google_email` / `google_password` / `google_totp_secret`
  options (password schema) for the dedicated account; the panel
  button signs in once in headed Chromium (TOTP if configured),
  extracts My Activity in that session, exports fresh cookies and
  polls once so polling continues. Wrong password/captcha/phone
  confirmation/challenge: stop immediately, no retry. No schedule
  yet; My Activity rows still not written to statistics. Warning:
  dedicated account only, password stored in add-on config on
  HAOS, readable by HA admins/unencrypted backups; never logged,
  sent only to Google sign-in.
- **Công tắc bật/tắt `poll_schedule`.** Option
  `poll_schedule_enabled` (mặc định bật); tắt thì dùng poll cố
  định `poll_minutes`, các khung vẫn được giữ. / **Poll-schedule
  on/off toggle.** `poll_schedule_enabled` (default on); off uses
  fixed `poll_minutes`, frames stay saved.

## 0.6.0

- **Ghi nhận theo thứ tự xem, kể cả xem lại.** Theo yêu cầu người
  dùng 2026-12-25: hiện đúng thứ tự clip đã xem theo mốc poll, bất
  kể clip đã xem trước đó hay chưa, để không mất thông tin. Clip
  xem từ lượt poll trước nhảy lên đầu lịch sử theo thứ tự ngược
  thứ tự xem; clip không xem giữ nguyên thứ tự cũ ở dưới (đuôi có
  thể bị cắt bởi `history_depth`, clip bị xoá khỏi lịch sử chỉ
  biến mất, clip cũ lạ khi tăng depth chỉ lọt vào đuôi). Add-on
  tìm điểm cắt k nhỏ nhất mà phần dưới hợp lệ, ghi k clip trên
  đầu thành sự kiện theo đúng thứ tự xem (đảo ngược top-k) với
  giờ poll; xem lại ghi thành sự kiện mới, cảnh báo từ khoá nhạy
  cảm cũng bắn cho lượt xem lại. Danh sách hôm nay theo thứ tự
  ghi nhận; mục chẩn đoán phân loại **đã xem từ lượt poll trước /
  không đổi thứ tự**. Sự kiện cũ giữ nguyên; lượt poll đầu sau
  cập nhật so với snapshot cuối như thường; không trùng lịch sử
  (xoá lịch sử/đổi tài khoản) thì đặt lại mốc, không ghi.
  Giới hạn thật: thứ tự trong một khoảng poll suy từ top-k đảo
  ngược; clip xem rồi bị đẩy khỏi cửa sổ depth trước lượt poll
  vẫn sót; xem lại liên tiếp cùng một clip chỉ còn một mục lịch
  sử nên đếm một lần; chuỗi xem lại khôi phục đúng thứ tự cũ
  (xem lại clip trên cùng, hoặc xem b rồi a khi thứ tự cũ là
  a,b) không phân biệt được với không xem nên bị đếm thiếu. /
  **Order-based recording, rewatches included.** Per the user's
  2026-12-25 design: show the exact order of clips watched by
  poll milestones, regardless of whether a clip was watched
  before, to avoid missing information. Clips watched since the
  last poll move to the top of the history in reverse watch
  order; unwatched clips keep their previous order below (tail
  may be truncated by `history_depth`, deleted clips vanish,
  older unknown clips from widening depth only enter as a tail).
  The add-on finds the smallest split k with a valid suffix and
  records the top-k as events in watch order (reverse of top-k)
  at the poll time; rewatches become new events and sensitive
  keyword alerts fire for them too. Today's list is in recorded
  order; diagnostics classify **watched since last poll /
  unchanged order**. Existing events are untouched; the first
  poll after updating diffs against the last snapshot normally;
  zero overlap (history cleared/account changed) re-baselines
  with no events. Real limits: order within one poll interval is
  inferred from reverse top-k; clips watched then pushed beyond
  the depth window before a poll are still missed; identical
  adjacent rewatches collapse to one history entry and count
  once; a rewatch sequence restoring the previous order
  (rewatching the top clip, or watching b then a when the old
  order was a,b) is indistinguishable from no watch and is
  under-counted.
- **Chống nhiễm snapshot + lịch sử poll.** Kiểm chứng máy thật
  2026-12-25 15:19: clip mới ghi nhận đúng (2 clip mới trên đầu,
  49 mục — máy đang đặt `history_depth` 50 nên 49 là bình
  thường, không phải bằng chứng co hẹp). Nhưng trước đó vài clip
  xem gần đây (gồm clip 14:13) đã ở trạng thái “đã biết” trong
  snapshot mà chưa từng được ghi, poll vẫn OK; nguyên nhân chưa
  chứng minh được. Đường khả thi nhất: một lượt poll mà feed
  yt-dlp trả về rỗng/cụt mạnh đã đè snapshot tốt, lượt poll đầy
  đủ kế tiếp so với snapshot nhiễm đó và nuốt clip. Nay lượt
  poll trả 0 mục, hoặc ít hơn một nửa snapshot trước (khi
  snapshot trước từ 20 mục), bị từ chối với trạng thái
  `suspicious_entries`: không ghi clip, không đè snapshot, không
  đổi trạng thái phiên; lượt poll tốt tiếp theo so với snapshot
  tốt cuối cùng và bù lại. Snapshot rỗng trên đĩa được coi là
  chưa có mốc kèm cảnh báo log, không nuốt lặng. Panel thêm mục
  **Lịch sử poll (10 lượt gần nhất)** (giờ, trạng thái, số mục,
  clip mới, chi tiết; `/api/status` thêm `poll_history`) để việc
  co hẹp/nhiễm nhìn thấy được. Lưu ý `history_depth` 50: mở hơn 50 clip giữa hai lượt poll
  có thể sót clip bị đẩy khỏi cửa sổ — nhất là khung poll 150
  phút. /
  **Snapshot-poisoning guard + poll history.** Verified on the
  real install 2026-12-25 15:19: new clips record correctly
  (2 new at the top, 49 entries — that install runs
  `history_depth` 50, so 49 is expected, not shrinkage
  evidence). Earlier, though, several recently watched clips
  (including the 14:13 one) were already “known” in the snapshot
  without ever being recorded, with polls OK; the cause is
  unproven. The most plausible path: a poll whose yt-dlp feed
  came back empty or drastically truncated overwrote the good
  snapshot, and the next full poll diffed against the poisoned
  one and swallowed clips. Now a poll returning 0 entries, or
  fewer than half the previous snapshot (when that snapshot had
  at least 20 entries), is rejected as `suspicious_entries`:
  nothing recorded, snapshot not overwritten, session state
  unchanged; the next healthy poll diffs against the last good
  snapshot and catches up. An empty snapshot on disk is treated
  as no baseline with a log warning instead of silently
  swallowing. The panel gains **Poll history (last 10 polls)**
  (time, status, entries, new clips, detail; `/api/status`
  gains `poll_history`) so shrinkage/poisoning is visible. Note
  on `history_depth` 50: opening more than 50 clips between
  polls can miss clips pushed out of the window — especially in
  a 150-minute poll frame.

## 0.5.8 (chẩn đoán / diagnostics)

- **Chẩn đoán snapshot poll.** Poll báo OK nhưng vài clip xem gần
  đây không vào thống kê (kiểm chứng 2026-12-25: clip xem 14:13,
  poll 14:42/14:57/15:04 đều OK, vẫn 9 clip, mới nhất ghi nhận
  12:56) mà chưa rõ yt-dlp không trả clip, luật mốc loại clip,
  hay đó là lượt xem lại đã có trong snapshot. Panel nay có mục
  **Lịch sử yt-dlp lần poll cuối (15 mục đầu)**: đúng thứ yt-dlp
  trả về, mới nhất trước, kèm tổng số mục, số clip mới, vị trí
  mốc sâu nhất và phân loại từng clip (mới — đã ghi / đã biết /
  lạ dưới mốc — bị loại / mốc đầu tiên / không trùng). Dữ liệu
  lưu trong SQLite nên qua restart vẫn còn; `/api/status` thêm
  `last_snapshot_debug`; log mỗi poll thêm `top video_id` và vị
  trí mốc. Chỉ chẩn đoán, **không đổi logic ghi nhận**; việc My
  Activity tạm dừng. / **Poll snapshot diagnostics.** Polls
  report OK yet some recently watched clips never reach the
  statistics (verified 2026-12-25: clip watched 14:13, polls at
  14:42/14:57/15:04 all OK, still 9 clips, latest recorded
  12:56), with no evidence whether yt-dlp omits them, the
  boundary rule drops them, or they are rewatches already in
  the snapshot. The panel now shows **yt-dlp history at last
  poll (first 15 entries)**: exactly what yt-dlp returned,
  newest first, with total entries, new count, deepest-known
  position and per-clip classification (new — recorded / known /
  unknown below boundary — dropped / baseline / no overlap).
  Stored in SQLite across restarts; `/api/status` gains
  `last_snapshot_debug`; each poll log line adds the top
  `video_id` and boundary position. Diagnostics only, **no
  recording-logic change**; My Activity work is paused.

## 0.5.7 (thử nghiệm / experimental)

- **My Activity: trích xuất trong phiên đăng nhập sống.** Kiểm
  chứng máy thật 2026-12-25 14:57: tiêm cookie thành công 48
  ok/0 lỗi, 26 cookie google, nhưng trang YouTube-trước vẫn
  `signed_out` và My Activity vẫn trang chào, trong khi poll
  yt-dlp bằng cùng `cookies.txt` vẫn OK; đăng nhập tay trong
  trình duyệt headed thì danh sách hiện trong phiên sống đó.
  Kết luận: lần mở tự động không hồi sinh được phiên từ profile
  hay cookie đã xuất (có thể do thông tin phiên gắn với thiết
  bị), chỉ phiên đăng nhập sống mới dùng được. Panel nay có nút
  **Trích xuất My Activity trong phiên này** trong thẻ đăng
  nhập: đăng nhập → mở `myactivity.google.com/product/youtube`
  thấy danh sách → bấm nút (add-on điều hướng tab hiện tại tới
  My Activity, trích xuất, rồi quay lại YouTube history, không
  đóng trình duyệt đăng nhập) → bấm **Xong**. Nút trích xuất tự
  động cũ giữ lại làm chẩn đoán, hướng dẫn đã sửa trung thực.
  Giới hạn bảo vệ phiên giữ nguyên; chưa ghi thống kê. /
  **My Activity: extract inside the live login session.**
  Verified 2026-12-25 14:57: cookie injection succeeded 48
  ok/0 errors with 26 google cookies, yet the YouTube-first
  page stayed `signed_out` and My Activity stayed on the
  welcome shell, while yt-dlp polling with the same
  `cookies.txt` was fine; manual sign-in in the headed browser
  shows the list in that live session. Automated launches
  cannot resurrect the session from the profile or exported
  cookies (possibly device-bound session credentials); only
  the live signed-in session works. The login card now has an
  **Extract My Activity in this session** button: sign in →
  open `myactivity.google.com/product/youtube` until the list
  shows → click it (the add-on navigates the current tab to
  My Activity, extracts, navigates back to YouTube history,
  and does not stop the login browser) → click **Done**. The
  automated extraction button stays as a diagnostic with
  honest guidance. Session safeguards unchanged; nothing
  written to statistics.

## 0.5.6 (thử nghiệm / experimental)

- **My Activity: tiêm cookie đã xuất vào Chromium trước khi mở
  YouTube.** Chẩn đoán máy thật 2026-12-25 14:49: trang
  YouTube-trước trong Chromium trích xuất báo `signed_out`
  ("Watch history isn't viewable when signed out") dù đủ cookie
  phiên chính (SID/HSID/SSID/APISID/SAPISID/__Secure-1PSID/3PSID/
  __Secure-1PAPISID/3PAPISID, thiếu LOGIN_INFO), trong khi poll
  yt-dlp bằng `/data/cookies.txt` vẫn OK — phiên trong profile
  chết giữa các lần mở tự động, file cookie đã xuất mới là nguồn
  phiên còn sống. Trích xuất nay đọc `cookies.txt` (gồm tiền tố
  `#HttpOnly_`), tiêm cookie google/youtube qua CDP
  `Network.setCookies` trước điều hướng đầu tiên (xử lý quy tắc
  `__Host-`/`__Secure-`, cookie phiên không hạn, bỏ cookie hết
  hạn; batch lỗi thì thử từng cookie), rồi mới chạy luồng
  YouTube-trước → My Activity như cũ. Dòng chẩn đoán thêm trạng
  thái tiêm + số tiêm được/lỗi/bỏ/hết hạn (chỉ đếm, không giá
  trị). Thiếu file cookie thì ghi trạng thái và chạy tiếp như
  cũ. Sau trích xuất **không** xuất cookie đè lên `cookies.txt`
  ở bản này, tránh làm hỏng file đang poll tốt. Giới hạn bảo vệ
  phiên giữ nguyên; chưa ghi thống kê. / **My Activity: inject
  the exported cookies into Chromium before opening YouTube.**
  Real-machine diagnostic 2026-12-25 14:49: the YouTube-first
  page in the extraction Chromium reported `signed_out` ("Watch
  history isn't viewable when signed out") despite all key
  session cookies being present (SID/HSID/SSID/APISID/SAPISID/
  __Secure-1PSID/3PSID/__Secure-1PAPISID/3PAPISID, LOGIN_INFO
  missing), while yt-dlp polling with `/data/cookies.txt` still
  worked — the profile session dies between automated launches
  and the exported cookie file is the live session source.
  Extraction now reads `cookies.txt` (including the `#HttpOnly_`
  prefix), injects google/youtube cookies via CDP
  `Network.setCookies` before the first navigation
  (`__Host-`/`__Secure-` prefix rules, session cookies without
  expiry, expired cookies skipped; per-cookie fallback if the
  batch fails), then runs the existing YouTube-first → My
  Activity flow. The debug line adds injection status +
  injected/failed/skipped/expired counts (counts only, never
  values). A missing cookie file is recorded and the flow
  continues as before. Cookies are **not** re-exported over
  `cookies.txt` after extraction in this version, so a bad run
  cannot clobber the file that polls fine. Session safeguards
  unchanged; still no statistics writes.

## 0.5.5 (thử nghiệm / experimental)

- **My Activity: chẩn đoán phiên sâu hơn, không đổi hành vi.**
  Trên máy thật 2026-12-25 14:42 phiên panel OK, poll thủ công OK,
  nhưng trích xuất headed YouTube-trước vẫn rơi vào trang chào
  "Welcome to My Activity" kèm chữ "Sign in" (cookie google
  11/youtube 12/khác 10, UA Chrome thường, webdriver không) —
  cookie YouTube cho yt-dlp sống trong khi
  myactivity.google.com coi profile là chưa đăng nhập. Dòng chẩn
  đoán nay thêm: tên cookie theo domain google/youtube (chỉ tên,
  không giá trị), có/thiếu từng cookie phiên chính (SID, HSID,
  SSID, APISID, SAPISID, __Secure-1PSID/3PSID,
  __Secure-1PAPISID/3PAPISID, LOGIN_INFO, VISITOR_INFO1_LIVE),
  trạng thái đăng nhập của trang YouTube-trước (avatar hay nút
  Sign in/Đăng nhập, số link video, chữ đầu trang), và link trên
  trang chào (chữ + host/path, chỉ giữ `service` và đích
  `continue` dạng host/path). Giới hạn bảo vệ phiên giữ nguyên;
  chưa ghi thống kê. / **My Activity: deeper session diagnostics,
  no behaviour change.** On the real machine 2026-12-25 14:42 the
  panel session was OK and a manual poll succeeded, yet headed
  YouTube-first extraction still landed on the "Welcome to My
  Activity" shell with "Sign in" text (cookies google
  11/youtube 12/other 10, normal Chrome UA, no webdriver) —
  YouTube cookies for yt-dlp work while myactivity.google.com
  treats the profile as signed out. The debug line now adds:
  cookie names by google/youtube domain (names only, never
  values), presence/absence of each key session cookie (SID,
  HSID, SSID, APISID, SAPISID, __Secure-1PSID/3PSID,
  __Secure-1PAPISID/3PAPISID, LOGIN_INFO, VISITOR_INFO1_LIVE),
  the YouTube-first page's sign-in state (avatar vs Sign
  in/Đăng nhập button, video-link count, page-text start), and
  welcome-page links (text + host/path, keeping only `service`
  and the `continue` target as host/path). Session safeguards
  unchanged; still no statistics writes.

## 0.5.4 (thử nghiệm / experimental)

- **My Activity: YouTube-trước + đóng trình duyệt êm + chẩn đoán
  sâu.** Headed một mình không sửa được trang chào: trên máy thật
  (2026-12-25) trích xuất headed vào thẳng My Activity vẫn rơi vào
  "Welcome to My Activity" (0 link, 270 ký tự, 4,8 giây), và cookie
  poll chết sau các lần chạy trích xuất. Hai khác biệt so với luồng
  thủ công đã hiện danh sách: màn hình đăng nhập mở YouTube history
  trước rồi người dùng mới vào My Activity trong cùng phiên; và mọi
  chế độ trình duyệt trước đây kết thúc bằng terminate, có thể không
  ghi kịp profile/cookie xuống đĩa. Nay trích xuất mở YouTube
  history trước, chờ ~4 giây, ghi lại trang đáp, rồi mới vào My
  Activity; trang YouTube-trước là trang đăng nhập thì báo
  `session_dead` riêng và không mở My Activity. Mọi chế độ
  (đăng nhập/làm mới cookie/trích xuất) đóng êm bằng CDP
  `Browser.close` có giới hạn thời gian, thất bại mới terminate.
  Dòng chẩn đoán thêm: trang YouTube-trước, số cookie theo domain
  (chỉ đếm, không giá trị), User-Agent, `navigator.webdriver`, chữ
  đầu trang khi không có danh sách. Giới hạn bảo vệ phiên giữ
  nguyên. / **My Activity: YouTube-first navigation, graceful
  browser shutdown, deeper debug.** Headed alone did not fix the
  welcome shell: on the real machine (2026-12-25) headed extraction
  navigating straight to My Activity still landed on "Welcome to
  My Activity" (0 links, 270 chars, 4.8s), and poll cookies died
  after extraction runs. Two differences from the manual flow that
  renders the list: the login browser opens YouTube history first
  and the user navigates to My Activity within the live session;
  and every browser mode used to end via terminate, which may not
  flush profile/cookies. Extraction now opens YouTube history
  first, waits ~4s, records the landing, then navigates to My
  Activity; a login-page landing reports `session_dead` distinctly
  and My Activity is not opened. Every mode (login/cookie
  refresh/extraction) shuts down gracefully via bounded CDP
  `Browser.close`, terminating only on failure. Debug line adds:
  YouTube-first landing, cookie counts by domain (counts only,
  never values), user agent, `navigator.webdriver`, page-text start
  when no list rendered. Session-protection limits unchanged.

## 0.5.3 (thử nghiệm / experimental)

- **Trích xuất My Activity chạy headed trên Xvfb thay vì headless.**
  Bằng chứng trên máy thật (2026-12-25): trong Chromium đăng nhập
  headed của add-on, trang `myactivity.google.com/product/youtube`
  hiện đầy đủ danh sách hoạt động; nhưng trích xuất headless cùng
  profile vẫn rơi vào trang chào "Welcome to My Activity" (0 link,
  270 ký tự) — Google phục vụ trang chào cho trình duyệt headless
  dù phiên đăng nhập còn tốt. Nay trích xuất mở Chromium headed
  trên màn hình ảo Xvfb riêng (không VNC, không ai xem), vào đúng
  URL đã kiểm chứng `.../product/youtube?pli=1`. Không giả mạo
  User-Agent/stealth. Làm mới cookie YouTube vẫn headless như cũ.
  Giới hạn bảo vệ phiên giữ nguyên: thủ công, 1 lần thử, chờ
  10 phút, tối đa 90 giây/3 lần Tải thêm/500 dòng, gặp thách thức
  dừng ngay, không ghi thống kê. RAM dùng thêm một chút trong vài
  giây trích xuất chạy. / **My Activity extraction now runs headed
  on Xvfb instead of headless.** Real-machine evidence
  (2026-12-25): the add-on's headed login Chromium renders the
  full activity list at `myactivity.google.com/product/youtube`,
  but headless extraction with the same profile still landed on
  the "Welcome to My Activity" shell (0 links, 270 chars) — Google
  serves the shell to headless browsers even with a valid session.
  Extraction now opens headed Chromium on a private Xvfb display
  (no VNC, nothing user-facing) at the verified
  `.../product/youtube?pli=1` URL. No UA spoofing/stealth. YouTube
  cookie refresh stays headless. Session-protection limits
  unchanged: manual only, one attempt, 10-minute cooldown, at most
  90 seconds/3 Load-more clicks/500 rows, abort on challenge,
  nothing written to statistics. Slightly higher RAM during the
  seconds-long extraction run.

## 0.5.2 (thử nghiệm / experimental)

- **Viết lại trích xuất My Activity theo cấu trúc trang thật** (kiểm
  chứng trên trang đã đăng nhập của người dùng, 2026-12-25): đọc thẻ
  `[role=listitem]` dưới tiêu đề ngày `h2` ("Hôm nay", "9 tháng 12"
  — không có năm, tự suy năm và xử lý qua năm mới), một dòng mỗi
  thẻ (khử trùng link tiêu đề/link phát), loại dòng tìm kiếm theo
  dạng link, lấy giờ "HH:MM •" trước nút Chi tiết (không lấy dòng
  "Đã xem lúc …" của thẻ quảng cáo, không lấy thời lượng clip).
  Cuộn trang không tải thêm dòng nên thay bằng bấm nút **Tải
  thêm** tối đa 3 lần khi dòng cũ nhất còn trong mốc hôm qua.
  Lần chạy thật đầu tiên của add-on rơi vào trang chào chưa đăng
  nhập "Welcome to My Activity" và báo "OK: 0 dòng" — nay trạng
  thái này báo riêng `not_signed_in` kèm hướng dẫn mở màn hình
  đăng nhập, vào `myactivity.google.com/product/youtube` đăng
  nhập/xác nhận một lần rồi chạy lại. Vẫn chỉ thủ công, không ghi
  thống kê, giới hạn bảo vệ phiên giữ nguyên. / **My Activity
  extraction rewritten against the verified real page structure**
  (checked on the user's signed-in page, 2026-12-25): reads
  `[role=listitem]` cards under `h2` date headers ("Hôm nay",
  "9 tháng 12" — no year, inferred with year-rollover handling),
  one row per card (title/play anchor dedupe), search rows excluded
  by link shape, card time taken from "HH:MM •" before Details
  (never the ad card's "Watched at …" line or the video duration).
  Window scroll does not append rows, so paging now clicks
  **Load more** at most 3 times while the oldest row is still
  within yesterday's cutoff. The add-on's first real run landed on
  the unauthenticated "Welcome to My Activity" shell and reported
  "OK: 0 rows" — that state now reports `not_signed_in` with
  instructions to open the login screen, sign in at
  `myactivity.google.com/product/youtube` once, then run again.
  Still manual only, nothing written to statistics,
  session-protection limits unchanged.

## 0.5.1 (thử nghiệm / experimental)

- **Chẩn đoán cho lần trích xuất My Activity đầu tiên ra 0 dòng**:
  kết quả trong panel nay kèm dòng chẩn đoán (trang cuối, tiêu đề,
  tổng số link/link xem, tiêu đề ngày tìm thấy, độ dài chữ trên
  trang, có banner đồng ý hay không, và số dòng bị bỏ theo từng lý
  do: không phải link xem, thiếu ngày, ngày không đọc được, thiếu
  giờ, cũ hơn mốc, trùng) để lần chạy tiếp theo chỉ đúng khâu
  hỏng. Đồng thời chờ nội dung tải xong (tối đa 15 giây) thay vì
  ngủ cố định, gắn ngày dự phòng từ chữ xung quanh thẻ, tìm giờ
  rộng hơn trong thẻ cha (ưu tiên "HH:MM · Chi tiết" hơn thời
  lượng clip), cuộn cả khung cuộn bên trong trang, và nhận link
  xem trên youtube.com/m./music./youtu.be/shorts/live. Vẫn chỉ
  chạy thủ công, không ghi thống kê, giới hạn bảo vệ phiên giữ
  nguyên. / **Diagnostics for the first My Activity extraction
  returning 0 rows**: the panel result now includes a debug line
  (final page, title, total/watch link counts, date headings found,
  page text length, consent banner presence, and rows dropped by
  reason) so the next run pinpoints the failing stage. Also waits
  for content to render (up to 15s) instead of a fixed sleep, falls
  back to date text around the card, searches ancestors more
  broadly for the watch time (preferring "HH:MM · Details" over a
  video duration), scrolls inner scroll containers, and accepts
  watch links on youtube.com/m./music./youtu.be/shorts/live. Still
  manual only, nothing written to statistics, session-protection
  limits unchanged.

## 0.5.0 (thử nghiệm / experimental)

- **Thử nghiệm chẩn đoán My Activity** (chưa phải tính năng chính
  thức): nút **Thử trích xuất My Activity (thử nghiệm)** trong panel
  mở trang lịch sử hoạt động YouTube của Google bằng profile
  Chromium đã đăng nhập, trích xuất các lượt xem từ hôm qua tới nay
  kèm giờ xem chính xác tới phút, rồi hiện kết quả mẫu trong panel.
  Chỉ chạy thủ công, một lần thử, không retry, chờ 10 phút mới chạy
  lại được, tối đa 90 giây/10 lần cuộn/500 dòng; gặp trang đăng
  nhập/xác minh của Google là dừng ngay không tương tác. **Chưa ghi
  gì vào thống kê, chưa có lịch tự động.** Mục đích là kiểm chứng
  trích xuất có ổn định và có làm Google thách thức phiên đăng nhập
  hay không trước khi quyết định làm tính năng bổ sung giờ chính
  xác. / **Experimental My Activity diagnostic** (not an official
  feature yet): the panel button **Try My Activity extraction
  (experimental)** opens Google's YouTube activity page with the
  logged-in Chromium profile, extracts watches since yesterday with
  exact watch times to the minute, and shows a sample result in the
  panel. Manual only, one attempt, no retries, 10-minute cooldown,
  capped at 90 seconds/10 scrolls/500 rows; a Google
  login/verification page aborts immediately with no interaction.
  **Nothing is written to statistics and there is no schedule yet.**
  The goal is to verify whether extraction is stable and whether it
  makes Google challenge the login session before deciding on an
  exact-timestamp enrichment feature.

## 0.4.0

- Thêm option `poll_schedule`: tần suất poll khác nhau theo khung
  giờ, mỗi dòng dạng `"HH:MM-HH:MM=số_phút"` (ví dụ đêm
  `"22:30-06:00=60"`, ngày `"06:00-16:30=15"`, chiều tối
  `"16:30-22:30=5"`). Để trống giữ nguyên poll cố định theo
  `poll_minutes`; giờ không thuộc khung nào dùng `poll_minutes`;
  khung vắt qua nửa đêm được hỗ trợ; khung chồng nhau thì khung
  khai trước thắng; dòng sai định dạng bị bỏ qua và ghi log; số
  phút ngoài 5–1440 bị kẹp vào khoảng này kèm cảnh báo log. Giấc
  ngủ giữa hai lần poll bị chặn ở mốc chuyển khung nên poll đúng
  lúc khung mới bắt đầu. Panel hiện chu kỳ poll hiện tại và giờ
  lượt poll tới. / New `poll_schedule` option: different poll
  frequency per time-of-day frame, one `"HH:MM-HH:MM=minutes"`
  line each (e.g. night `"22:30-06:00=60"`, day
  `"06:00-16:30=15"`, evening `"16:30-22:30=5"`). Empty keeps the
  fixed `poll_minutes` interval; uncovered hours fall back to
  `poll_minutes`; frames may wrap past midnight; overlapping
  frames: first listed wins; malformed lines are skipped and
  logged; minutes outside 5-1440 are clamped with a log warning.
  The sleep between polls is capped at the next frame boundary so
  polling resumes exactly when a new frame starts. The panel shows
  the current poll interval and the next scheduled poll time.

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
