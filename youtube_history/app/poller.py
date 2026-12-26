"""Watch-history poller: yt-dlp -> snapshot diff -> events.

Failure policy:
- Auth failure -> one headless cookie refresh -> retry yt-dlp once.
- Still failing / login challenge -> NEED_LOGIN state + one HA
  notification (not repeated until a successful poll resets it).
- Any other error is logged and the poller keeps running.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta
from urllib.parse import quote

import aiohttp

from .browser import BrowserBusy, BrowserManager, NeedLogin
from .config import Config
from .history import (
    Clip,
    detect_watched_events,
    has_snapshot_overlap,
    looks_like_auth_failure,
    parse_oembed_channel,
    parse_ytdlp_history,
    snapshot_debug,
    suspicious_snapshot,
)
from .keywords import match_keyword
from .notify import (
    alert_sensitive_clip,
    fire_clip_event,
    fire_session_event,
    notify_need_login,
)
from .schedule import interval_at, parse_schedule, sleep_seconds
from .store import STATE_NEED_LOGIN, STATE_OK, Store

log = logging.getLogger(__name__)

YTDLP_TIMEOUT = 120
CHANNEL_FETCH_TIMEOUT = 10  # seconds per oEmbed request
CHANNEL_FETCH_CAP = 50  # oEmbed fetches per poll (new clips + backfill)
CHANNEL_FETCH_CONCURRENCY = 5


class Poller:
    def __init__(self, cfg: Config, store: Store, browser: BrowserManager):
        self.cfg = cfg
        self.store = store
        self.browser = browser
        self._poll_lock = asyncio.Lock()
        self.last_result: dict = {}
        self.schedule_frames, warnings = parse_schedule(cfg.poll_schedule)
        if not cfg.poll_schedule_enabled:
            # Frames stay saved in options; just ignored while off.
            self.schedule_frames = []
        for warning in warnings:
            log.warning("%s", warning)
        if self.schedule_frames:
            log.info(
                "poll_schedule active: %s (uncovered hours use %d min)",
                ", ".join(f.raw for f in self.schedule_frames),
                cfg.poll_minutes,
            )
        # Next scheduled (automatic) poll; manual polls never move it.
        self.next_poll_at: datetime | None = None

    def schedule_status(self) -> dict:
        """Current interval + next scheduled poll, for the panel."""
        now = self.store.now()
        return {
            "current_interval_minutes": interval_at(
                self.schedule_frames, now, self.cfg.poll_minutes
            ),
            "next_poll_at": self.next_poll_at.isoformat() if self.next_poll_at else None,
            "schedule_active": bool(self.schedule_frames),
        }

    async def _run_ytdlp(self) -> tuple[int, str, str]:
        cmd = [
            "yt-dlp",
            "--cookies", str(self.cfg.cookies_file),
            "--flat-playlist",
            "--playlist-end", str(self.cfg.history_depth),
            "--dump-single-json",
            "--no-progress",
            ":ythis",
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=YTDLP_TIMEOUT)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return 124, "", f"yt-dlp timed out after {YTDLP_TIMEOUT}s"
        return proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")

    async def _fetch_channel(self, session: aiohttp.ClientSession,
                             sem: asyncio.Semaphore, video_id: str) -> str:
        """Channel name via YouTube oEmbed (no auth/cookies). "" on failure."""
        watch_url = f"https://www.youtube.com/watch?v={video_id}"
        url = ("https://www.youtube.com/oembed?url="
               + quote(watch_url, safe="") + "&format=json")
        try:
            async with sem:
                async with session.get(
                    url,
                    timeout=aiohttp.ClientTimeout(total=CHANNEL_FETCH_TIMEOUT),
                ) as resp:
                    if resp.status != 200:
                        return ""
                    return parse_oembed_channel(await resp.text())
        except Exception as exc:  # noqa: BLE001 - never fail the poll
            log.warning("Channel oEmbed fetch failed for %s: %s", video_id, exc)
            return ""

    async def _enrich_channels(self, new_clips: list[Clip]) -> None:
        """Fill missing channels: new clips first, then backfill old events.

        Flat-playlist history entries carry no channel, so fetch the
        channel per clip from oEmbed. Capped per poll with small
        concurrency; failures leave the channel blank.
        """
        targets: list[tuple[str, Clip | None]] = [
            (clip.video_id, clip) for clip in new_clips if not clip.channel
        ]
        seen = {video_id for video_id, _ in targets}
        if len(targets) < CHANNEL_FETCH_CAP:
            for row in self.store.events_missing_channel(limit=CHANNEL_FETCH_CAP):
                video_id = row["video_id"]
                if video_id in seen:
                    continue
                seen.add(video_id)
                targets.append((video_id, None))
                if len(targets) >= CHANNEL_FETCH_CAP:
                    break
        targets = targets[:CHANNEL_FETCH_CAP]
        if not targets:
            return
        sem = asyncio.Semaphore(CHANNEL_FETCH_CONCURRENCY)
        async with aiohttp.ClientSession() as session:
            channels = await asyncio.gather(*(
                self._fetch_channel(session, sem, video_id)
                for video_id, _ in targets
            ))
        for (video_id, clip), channel in zip(targets, channels):
            if not channel:
                # Cap oEmbed retries for deleted/private clips.
                self.store.mark_channel_attempt(video_id)
                continue
            if clip is not None:
                clip.channel = channel
            else:
                self.store.update_channel(video_id, channel)

    def _match_keywords(self, new_clips: list[Clip]) -> list[str]:
        """Matched sensitive keyword per clip ('' = no match).

        Always computed so alert history is stored even when alert
        delivery is toggled off.
        """
        return [
            match_keyword(clip.title, clip.channel,
                          self.cfg.sensitive_keywords,
                          self.cfg.exclude_keywords) or ""
            for clip in new_clips
        ]

    async def _alert_sensitive(self, new_clips: list[Clip], seen_at,
                               matched: list[str]) -> int:
        if not self.cfg.sensitive_alert_enabled:
            return 0
        alerts = 0
        for clip, keyword in zip(new_clips, matched):
            if not keyword:
                continue
            alerts += 1
            log.warning(
                "Sensitive clip matched keyword %r: %s (%s)",
                keyword, clip.title, clip.video_id,
            )
            data = {
                "video_id": clip.video_id,
                "title": clip.title,
                "channel": clip.channel,
                "url": clip.url,
                "keyword": keyword,
                "seen_at": seen_at.isoformat(),
            }
            await asyncio.to_thread(
                alert_sensitive_clip, data,
                self.cfg.sensitive_alert_event_enabled,
                self.cfg.sensitive_alert_notification_enabled,
            )
        return alerts

    async def _fire_clip_events(self, new_clips: list[Clip], seen_at,
                                matched: list[str]) -> None:
        if not self.cfg.clip_event_enabled:
            return
        for clip, keyword in zip(new_clips, matched):
            await asyncio.to_thread(fire_clip_event, {
                "video_id": clip.video_id,
                "title": clip.title,
                "channel": clip.channel,
                "url": clip.url,
                "duration": clip.duration,
                "matched_keyword": keyword,
                "seen_at": seen_at.isoformat(),
            })

    def _record_refresh(self, status: str, detail: str = "") -> None:
        self.store.set_state("last_cookie_refresh", json.dumps({
            "at": self.store.now().isoformat(),
            "status": status,
            "detail": detail[:300],
        }, ensure_ascii=False))

    def _set_need_login(self, reason: str) -> None:
        already = self.store.get_state("session_state") == STATE_NEED_LOGIN
        self.store.set_state("session_state", STATE_NEED_LOGIN)
        self.store.set_state("session_detail", reason[:500])
        if not already:
            notify_need_login()
            fire_session_event({
                "state": STATE_NEED_LOGIN,
                "previous_state": "OK",
                "detail": reason[:300],
                "at": self.store.now().isoformat(),
            })

    async def poll_once(self, reason: str = "scheduled") -> dict:
        if self._poll_lock.locked():
            return {"status": "busy", "detail": "Đang có lượt poll khác chạy / another poll is already running"}
        async with self._poll_lock:
            return await self._poll_locked(reason)

    async def _poll_locked(self, reason: str) -> dict:
        started = self.store.now()
        log.info("Poll started (%s)", reason)

        if not self.cfg.cookies_file.exists():
            self._set_need_login("Chưa có cookie. Hãy đăng nhập lần đầu trong panel. / No cookies yet. Please log in for the first time in the panel.")
            self.store.record_poll(started, "need_login", "cookies.txt missing")
            self.last_result = {"status": "need_login", "detail": "Chưa đăng nhập lần đầu / not logged in yet"}
            return self.last_result

        returncode, stdout, stderr = await self._run_ytdlp()

        if returncode != 0 and looks_like_auth_failure(stderr, returncode):
            log.warning("yt-dlp auth failure, trying cookie refresh: %s", stderr.strip()[-300:])
            try:
                await self.browser.refresh_cookies()
                self._record_refresh("ok")
            except NeedLogin as exc:
                self._record_refresh("need_login", str(exc))
                self._set_need_login(str(exc))
                self.store.record_poll(started, "need_login", str(exc))
                self.last_result = {"status": "need_login", "detail": str(exc)}
                return self.last_result
            except BrowserBusy as exc:
                self._record_refresh("busy", str(exc))
                self.store.record_poll(started, "busy", str(exc))
                self.last_result = {"status": "busy", "detail": str(exc)}
                return self.last_result
            except Exception as exc:  # noqa: BLE001
                self._record_refresh("error", str(exc))
                log.exception("Cookie refresh failed")
                self.store.record_poll(started, "error", f"refresh: {exc}")
                self.last_result = {"status": "error", "detail": f"Làm mới cookie lỗi / cookie refresh failed: {exc}"}
                return self.last_result
            returncode, stdout, stderr = await self._run_ytdlp()

        if returncode != 0:
            detail = stderr.strip()[-500:] or f"yt-dlp exit {returncode}"
            if looks_like_auth_failure(stderr, returncode):
                self._set_need_login(detail)
                status = "need_login"
            else:
                status = "error"
            log.error("Poll failed (%s): %s", status, detail)
            self.store.record_poll(started, status, detail)
            self.last_result = {"status": status, "detail": detail}
            return self.last_result

        try:
            clips = parse_ytdlp_history(stdout)
        except ValueError as exc:
            log.error("Cannot parse yt-dlp output: %s", exc)
            self.store.record_poll(started, "error", str(exc))
            self.last_result = {"status": "error", "detail": str(exc)}
            return self.last_result

        previous_ids = self.store.latest_snapshot_ids()
        # Snapshot poisoning guard: an empty or drastically truncated
        # feed must not overwrite the last good snapshot, or the next
        # healthy poll diffs against the poisoned one and swallows
        # clips as baseline/known. Record nothing, keep the snapshot
        # and the session state; the next good poll catches up.
        suspicious = suspicious_snapshot(previous_ids, len(clips))
        if suspicious:
            detail = (
                f"{suspicious}; snapshot kept, nothing recorded / "
                "giữ snapshot cũ, không ghi gì"
            )
            log.warning("Poll rejected (suspicious_entries): %s", detail)
            self.store.record_poll(
                started, "suspicious_entries", detail, entries=len(clips),
            )
            self.last_result = {
                "status": "suspicious_entries",
                "entries": len(clips),
                "previous_entries": len(previous_ids or []),
                "new_events": 0,
                "detail": detail,
                "at": self.store.now().isoformat(),
            }
            return self.last_result
        if previous_ids == []:
            # An empty snapshot on disk (pre-guard poisoning or manual
            # damage) must not silently swallow this poll: treat it
            # as no baseline, but say so in the log.
            log.warning(
                "Previous snapshot is empty; treating this poll as a "
                "fresh baseline (recording no events)"
            )
            previous_ids = None
        # Order-based: top-k moved clips (rewatches included),
        # chronological order. See history.watched_split.
        new_clips = detect_watched_events(previous_ids, clips)
        seen_at = self.store.now()
        # Channel first so keyword matching can use channel names too.
        # Baseline poll: new_clips is empty, so old clips never alert;
        # backfill still fills channels for events recorded earlier.
        await self._enrich_channels(new_clips)
        matched = self._match_keywords(new_clips)
        recorded = self.store.record_events(new_clips, seen_at, matched)
        alerts = await self._alert_sensitive(new_clips, seen_at, matched)
        await self._fire_clip_events(new_clips, seen_at, matched)
        # Panel view: what yt-dlp returned, in snapshot order, with
        # each clip's latest recorded poll time.
        debug = snapshot_debug(
            previous_ids, clips, new_clips, seen_at.isoformat(),
            channels=self.store.channels_for([c.video_id for c in clips[:15]]),
            recorded_times=self.store.recorded_times_for(
                [c.video_id for c in clips[:15]]),
        )
        self.store.save_snapshot_debug(debug)
        self.store.save_snapshot(clips, seen_at)
        if self.store.get_state("session_state") == STATE_NEED_LOGIN:
            fire_session_event({
                "state": STATE_OK,
                "previous_state": STATE_NEED_LOGIN,
                "detail": "",
                "at": seen_at.isoformat(),
            })
        self.store.set_state("session_state", STATE_OK)
        self.store.set_state("session_detail", "")
        self.store.set_state("last_poll_at", seen_at.isoformat())
        baseline = previous_ids is None
        # Non-empty previous snapshot with zero overlap: history cleared /
        # depth changed drastically / long outage. Treat as baseline reset
        # so old clips are not flooded into today.
        baseline_reset = bool(previous_ids) and bool(clips) and not has_snapshot_overlap(
            previous_ids, clips
        )
        if baseline_reset:
            log.warning(
                "No overlap with previous snapshot (%d previous, %d current); "
                "baseline reset, recording no new events",
                len(previous_ids), len(clips),
            )
        detail = (
            "baseline snapshot" if baseline
            else "baseline reset: no overlap with previous snapshot" if baseline_reset
            else ""
        )
        self.store.record_poll(
            started, "ok", detail,
            entries=len(clips), new_events=recorded,
        )
        log.info("Poll ok: %d history entries, %d new events, %d alerts, "
                 "top video_id=%s, boundary_position=%s%s",
                 len(clips), recorded, alerts,
                 clips[0].video_id if clips else "-",
                 debug["boundary_position"],
                 " (baseline)" if baseline else " (baseline reset)" if baseline_reset else "")
        self.last_result = {
            "status": "ok",
            "entries": len(clips),
            "new_events": recorded,
            "alerts": alerts,
            "baseline": baseline or baseline_reset,
            "baseline_reset": baseline_reset,
            "at": seen_at.isoformat(),
            "snapshot_debug": debug,
        }
        return self.last_result

    async def run_forever(self) -> None:
        # First poll shortly after start, then on the configured
        # interval. With poll_schedule, the sleep is capped at the next
        # frame boundary: waking there polls immediately, then the new
        # frame's interval applies.
        self.next_poll_at = self.store.now() + timedelta(seconds=10)
        await asyncio.sleep(10)
        while True:
            try:
                await self.poll_once("scheduled")
            except Exception:  # noqa: BLE001 - poller must survive anything
                log.exception("Unexpected poller error")
            now = self.store.now()
            delay = sleep_seconds(
                self.schedule_frames, now, self.cfg.poll_minutes
            )
            self.next_poll_at = now + timedelta(seconds=delay)
            await asyncio.sleep(delay)
