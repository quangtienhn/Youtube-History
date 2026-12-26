"""SQLite statistics store + ordered snapshot files.

The SQLite DB (events/polls/state) is included in HA backups. Snapshot
files live in /data/snapshots and are excluded from backups via
backup_exclude in config.yaml.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .history import Clip

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    title TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    duration REAL,
    first_seen_at TEXT NOT NULL,
    seen_date TEXT NOT NULL,
    matched_keyword TEXT NOT NULL DEFAULT '',
    channel_attempts INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_events_date ON events(seen_date, first_seen_at);
CREATE TABLE IF NOT EXISTS polls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    entries_count INTEGER NOT NULL DEFAULT 0,
    new_events INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# Session states shown in the UI.
STATE_OK = "OK"
STATE_NEED_LOGIN = "NEED_LOGIN"
STATE_UNKNOWN = "UNKNOWN"


class Store:
    def __init__(self, db_file: Path, snapshots_dir: Path, tz_name: str = "Asia/Saigon"):
        self.db_file = db_file
        self.snapshots_dir = snapshots_dir
        try:
            self.tz = ZoneInfo(tz_name)
        except Exception:  # noqa: BLE001 - no tzdata in some environments
            # Asia/Saigon has no DST; fixed UTC+7 is equivalent.
            self.tz = timezone(timedelta(hours=7))
        self._lock = threading.Lock()
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            # Migrations for pre-0.7.1 databases.
            cols = {r[1] for r in conn.execute("PRAGMA table_info(events)")}
            if "matched_keyword" not in cols:
                conn.execute("ALTER TABLE events ADD COLUMN matched_keyword"
                             " TEXT NOT NULL DEFAULT ''")
            if "channel_attempts" not in cols:
                conn.execute("ALTER TABLE events ADD COLUMN channel_attempts"
                             " INTEGER NOT NULL DEFAULT 0")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_file, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def now(self) -> datetime:
        return datetime.now(self.tz)

    # ---- state ---------------------------------------------------------
    def get_state(self, key: str, default: str = "") -> str:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_state(self, key: str, value: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO state(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    # ---- snapshots -----------------------------------------------------
    def latest_snapshot_ids(self) -> list[str] | None:
        files = sorted(self.snapshots_dir.glob("snapshot-*.json"))
        if not files:
            return None
        try:
            data = json.loads(files[-1].read_text(encoding="utf-8"))
            return [str(v) for v in data.get("video_ids", [])]
        except (OSError, ValueError):
            return None

    def save_snapshot(self, clips: list[Clip], taken_at: datetime, keep_days: int = 14) -> None:
        name = "snapshot-" + taken_at.strftime("%Y%m%dT%H%M%S") + ".json"
        payload = {
            "taken_at": taken_at.isoformat(),
            "video_ids": [c.video_id for c in clips],
            "clips": [c.to_dict() for c in clips],
        }
        (self.snapshots_dir / name).write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
        cutoff = taken_at - timedelta(days=keep_days)
        for old in self.snapshots_dir.glob("snapshot-*.json"):
            try:
                stamp = datetime.strptime(old.stem.removeprefix("snapshot-"), "%Y%m%dT%H%M%S")
                if stamp.replace(tzinfo=self.tz) < cutoff:
                    old.unlink()
            except (ValueError, OSError):
                continue

    # ---- events / polls ------------------------------------------------
    def record_events(self, clips: list[Clip], seen_at: datetime,
                      matched_keywords: list[str] | None = None) -> int:
        if not clips:
            return 0
        seen_date = seen_at.strftime("%Y-%m-%d")
        with self._lock, self._connect() as conn:
            conn.executemany(
                "INSERT INTO events(video_id,title,channel,url,duration,"
                "first_seen_at,seen_date,matched_keyword)"
                " VALUES(?,?,?,?,?,?,?,?)",
                [
                    (c.video_id, c.title, c.channel, c.url, c.duration,
                     seen_at.isoformat(), seen_date,
                     (matched_keywords[i] if matched_keywords else "") or "")
                    for i, c in enumerate(clips)
                ],
            )
        return len(clips)

    def events_missing_channel(self, limit: int = 20) -> list[dict]:
        """Most recent events with empty channel (for backfill)."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id,video_id,title,url FROM events"
                " WHERE channel='' AND channel_attempts < 3"
                " ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def channels_for(self, video_ids: list[str]) -> dict[str, str]:
        """Known channel names for video ids, from recorded events."""
        if not video_ids:
            return {}
        placeholders = ",".join("?" * len(video_ids))
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT video_id, channel FROM events"
                f" WHERE channel<>'' AND video_id IN ({placeholders})"
                " ORDER BY id",
                video_ids,
            ).fetchall()
        return {row["video_id"]: row["channel"] for row in rows}

    # ---- last poll snapshot diagnostics --------------------------------
    # Stored as JSON in the state table so the panel can show what
    # yt-dlp actually returned on the last poll, across restarts.
    def save_snapshot_debug(self, debug: dict) -> None:
        self.set_state("last_snapshot_debug", json.dumps(debug, ensure_ascii=False))

    def get_snapshot_debug(self) -> dict | None:
        raw = self.get_state("last_snapshot_debug", "")
        if not raw:
            return None
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    def recorded_times_for(self, video_ids: list[str]) -> dict[str, str]:
        """Latest recorded poll time (first_seen_at) per video id.

        Only clips with a recorded event appear; baseline/never-
        recorded clips are absent (panel shows —)."""
        if not video_ids:
            return {}
        placeholders = ",".join("?" * len(video_ids))
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT video_id, MAX(first_seen_at) AS recorded_at FROM events"
                f" WHERE video_id IN ({placeholders}) GROUP BY video_id",
                video_ids,
            ).fetchall()
        return {row["video_id"]: row["recorded_at"] for row in rows}

    def update_channel(self, video_id: str, channel: str) -> int:
        """Fill channel for all events of a video that lack one."""
        if not channel:
            return 0
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE events SET channel=? WHERE video_id=? AND channel=''",
                (channel, video_id),
            )
            return cur.rowcount

    def mark_channel_attempt(self, video_id: str) -> None:
        """Count a failed oEmbed lookup; backfill stops after 3 tries."""
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE events SET channel_attempts=channel_attempts+1"
                " WHERE video_id=? AND channel=''", (video_id,))

    def keyword_counts(self) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT matched_keyword AS keyword, COUNT(*) AS count"
                " FROM events WHERE matched_keyword<>''"
                " GROUP BY matched_keyword ORDER BY count DESC, keyword"
            ).fetchall()
        return [dict(r) for r in rows]

    def poll_health(self) -> dict:
        with self._lock, self._connect() as conn:
            ok = conn.execute(
                "SELECT finished_at FROM polls WHERE status='ok'"
                " ORDER BY id DESC LIMIT 1").fetchone()
            recent = conn.execute(
                "SELECT status, entries_count FROM polls"
                " ORDER BY id DESC LIMIT 100").fetchall()
        failures = 0
        for row in recent:
            if row["status"] == "ok":
                break
            failures += 1
        return {
            "last_ok_poll_at": ok["finished_at"] if ok else None,
            "consecutive_failed_polls": failures,
            "last_entries": recent[0]["entries_count"] if recent else None,
        }

    def record_poll(self, started: datetime, status: str, detail: str = "",
                    entries: int = 0, new_events: int = 0) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO polls(started_at,finished_at,status,detail,entries_count,new_events)"
                " VALUES(?,?,?,?,?,?)",
                (started.isoformat(), self.now().isoformat(), status, detail[:2000],
                 entries, new_events),
            )

    def clips_for_date(self, date_str: str, alerts_only: bool = False) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT video_id,title,channel,url,duration,first_seen_at,"
                "matched_keyword FROM events WHERE seen_date=?"
                + (" AND matched_keyword<>''" if alerts_only else "")
                + " ORDER BY first_seen_at, id",
                (date_str,),
            ).fetchall()
        return [dict(r) for r in rows]

    def recent_dates(self, limit: int = 31) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT seen_date AS date, COUNT(*) AS count FROM events"
                " GROUP BY seen_date ORDER BY seen_date DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def last_poll(self) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT started_at,finished_at,status,detail,entries_count,new_events"
                " FROM polls ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return dict(row) if row else None

    def today_count(self) -> int:
        return len(self.clips_for_date(self.now().strftime("%Y-%m-%d")))

    # ---- abnormal batch cleanup ---------------------------------------
    # A "flood" batch is many events recorded in the same minute (e.g.
    # the pre-0.2.1 set-difference diff after widening history_depth).
    CLEANUP_MIN_BATCH = 20

    def largest_batch_today(self, min_count: int = CLEANUP_MIN_BATCH) -> dict | None:
        """Largest same-minute batch of today's events, if >= min_count.

        Returns {"minute": "HH:MM", "count": n, "first_seen_at": iso}
        or None when no batch reaches the threshold.
        """
        today = self.now().strftime("%Y-%m-%d")
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT substr(first_seen_at, 1, 16) AS minute_key,"
                " MIN(first_seen_at) AS first_seen_at, COUNT(*) AS count"
                " FROM events WHERE seen_date=?"
                " GROUP BY minute_key ORDER BY count DESC, minute_key ASC LIMIT 1",
                (today,),
            ).fetchone()
        if row is None or row["count"] < min_count:
            return None
        return {
            "minute": row["minute_key"][11:16],
            "count": row["count"],
            "first_seen_at": row["first_seen_at"],
        }

    def delete_largest_batch_today(self, min_count: int = CLEANUP_MIN_BATCH) -> dict:
        """Delete today's largest same-minute batch if it is abnormal.

        Only events from that one minute today are removed. Returns
        {"deleted": n, "minute": "HH:MM"} or {"deleted": 0} when there
        is nothing abnormal to clean.
        """
        batch = self.largest_batch_today(min_count)
        if batch is None:
            return {"deleted": 0}
        today = self.now().strftime("%Y-%m-%d")
        minute_key = batch["first_seen_at"][:16]
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM events WHERE seen_date=?"
                " AND substr(first_seen_at, 1, 16)=?",
                (today, minute_key),
            )
            deleted = cur.rowcount
        return {"deleted": deleted, "minute": batch["minute"]}
