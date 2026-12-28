import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo

    SAIGON = ZoneInfo("Asia/Saigon")
except Exception:
    SAIGON = timezone(timedelta(hours=7))

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "youtube_history"))

from app.history import Clip
from app.store import Store

ROOT = Path(__file__).resolve().parents[1]


class StoreTest(unittest.TestCase):
    def test_events_snapshot_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            store = Store(tmp / "stats.db", tmp / "snapshots")
            now = datetime(2026, 12, 25, 21, 30, tzinfo=SAIGON)

            self.assertIsNone(store.latest_snapshot_ids())
            clips = [Clip("a", "Clip A", "Kênh A", "https://www.youtube.com/watch?v=a")]
            store.save_snapshot(clips, now)
            self.assertEqual(store.latest_snapshot_ids(), ["a"])

            self.assertEqual(store.record_events(clips, now), 1)
            rows = store.clips_for_date("2026-12-25")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["title"], "Clip A")
            self.assertEqual(store.clips_for_date("2026-12-24"), [])

            store.set_state("session_state", "OK")
            self.assertEqual(store.get_state("session_state"), "OK")
            self.assertEqual(store.get_state("missing", "fallback"), "fallback")

            store.record_poll(now, "ok", entries=1, new_events=1)
            last = store.last_poll()
            self.assertEqual(last["status"], "ok")
            self.assertEqual(last["new_events"], 1)


class SnapshotDebugStoreTest(unittest.TestCase):
    def test_roundtrip_and_channels(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            store = Store(tmp / "stats.db", tmp / "snapshots")
            self.assertIsNone(store.get_snapshot_debug())
            debug = {"taken_at": "2026-12-25T15:04:41+07:00", "entries": 200,
                     "new_events": 0, "boundary_position": 3,
                     "head": [{"position": 1, "video_id": "a", "title": "Clip A",
                               "channel": "", "url": "u", "recorded_at": None}]}
            store.save_snapshot_debug(debug)
            self.assertEqual(store.get_snapshot_debug(), debug)
            # survives a fresh Store on the same DB (restart)
            store2 = Store(tmp / "stats.db", tmp / "snapshots")
            self.assertEqual(store2.get_snapshot_debug()["head"][0]["video_id"], "a")

            now = datetime(2026, 12, 25, 15, 0, tzinfo=SAIGON)
            store.record_events([Clip("a", "Clip A", "Kênh A"),
                                 Clip("b", "Clip B")], now)
            self.assertEqual(store.channels_for(["a", "b", "zzz"]), {"a": "Kênh A"})
            self.assertEqual(store.channels_for([]), {})
            later = now + timedelta(hours=2)
            store.record_events([Clip("a", "Clip A", "Kênh A")], later)
            times = store.recorded_times_for(["a", "b", "zzz"])
            self.assertEqual(times["a"], later.isoformat())  # latest wins
            self.assertEqual(times["b"], now.isoformat())
            self.assertNotIn("zzz", times)
            self.assertEqual(store.recorded_times_for([]), {})

    def test_api_and_panel_expose_snapshot_debug(self):
        server = (ROOT / "youtube_history" / "app" / "server.py").read_text()
        self.assertIn('"last_snapshot_debug": store.get_snapshot_debug()', server)
        html = (ROOT / "youtube_history" / "app" / "static" / "index.html").read_text()
        self.assertIn('id="snapshotRows"', html)
        self.assertIn("last_snapshot_debug", html)
        self.assertIn("Lịch sử yt-dlp lần poll cuối (15 mục đầu)", html)
        self.assertIn("yt-dlp history at last poll (first 15 entries)", html)
        self.assertIn("Giờ poll ghi nhận", html)
        self.assertIn("Recorded at poll", html)
        self.assertNotIn("Phân loại", html)
        self.assertNotIn("pollHistory", html)
        self.assertNotIn("btnDiag", html)  # diagnostic removed in v0.7.3
        # Regression (v0.7.4): panel init must run on page load, or the
        # static i18n labels stay blank until the user presses Poll.
        self.assertIn("applyLanguage();\nrefreshStatus();\n</script>", html)
        self.assertNotIn("google_password", html.lower())
        self.assertNotIn("poll_history", server)
        self.assertNotIn("/api/myactivity/diag", server)
        self.assertNotIn("google_password", server.lower())
        # Regression (v0.7.5): panel HTML is served no-cache so a stale
        # ingress iframe cache cannot keep showing the previous
        # version's page after an update (seen 2026-12-27).
        self.assertIn(
            'PANEL_CACHE_CONTROL = "no-cache, no-store, must-revalidate"', server)
        self.assertIn('headers={"Cache-Control": PANEL_CACHE_CONTROL}', server)
        # v0.8.0: duration column (stored data, no thumbnail/API),
        # yt-dlp version in health line, Giao diện 1 HA-theme reading.
        self.assertIn("colDuration", html)
        self.assertIn("formatDuration(c.duration)", html)
        self.assertNotIn("i.ytimg.com", html)
        self.assertIn("ytdlpStale", html)
        self.assertIn("ytdlp_health", server)
        for var in ("--primary-background-color", "--card-background-color",
                    "--secondary-background-color", "--primary-text-color",
                    "--secondary-text-color", "--divider-color",
                    "--primary-color"):
            self.assertIn(var, html)
        self.assertIn("home-assistant", html)
        self.assertIn("MutationObserver", html)
        self.assertIn("applyHaTheme", html)
        # Shortened snapshot description (one line, both languages).
        self.assertIn("Mới nhất trước, đúng thứ yt-dlp trả về", html)
        # v0.8.1: clear Giao diện 1 frames (user feedback: v0.8.0
        # borders too faint vs TV Guard). Frames derive from the
        # theme text colour, not HA's faint divider colour.
        self.assertIn("--yh-frame: color-mix(in srgb, var(--yh-text)", html)
        self.assertIn("border: 1.5px solid var(--yh-frame)", html)
        self.assertIn("border: 1.5px solid var(--yh-frame-strong)", html)
        self.assertIn("letter-spacing: .09em", html)
        self.assertNotIn("Ghi nhận theo thứ tự: các clip trên đầu", html)


class CleanupBatchTest(unittest.TestCase):
    def make_store(self, tmp):
        return Store(Path(tmp) / "stats.db", Path(tmp) / "snapshots")

    def add(self, store, prefix, count, when):
        clips = [Clip(f"{prefix}{i}", f"Clip {prefix}{i}") for i in range(count)]
        store.record_events(clips, when)

    def test_deletes_only_todays_largest_minute_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            today = store.now().replace(hour=10, minute=10, second=0, microsecond=0)
            self.add(store, "flood", 90, today)                       # abnormal batch
            self.add(store, "real", 3, today.replace(hour=9, minute=49))
            self.add(store, "small", 5, today.replace(hour=11, minute=0))
            self.add(store, "yday", 30, today - timedelta(days=1))    # not today

            batch = store.largest_batch_today()
            self.assertEqual(batch["count"], 90)
            self.assertEqual(batch["minute"], "10:10")

            result = store.delete_largest_batch_today()
            self.assertEqual(result, {"deleted": 90, "minute": "10:10"})
            today_str = store.now().strftime("%Y-%m-%d")
            remaining = store.clips_for_date(today_str)
            self.assertEqual(len(remaining), 8)  # 3 real + 5 small kept
            self.assertTrue(all(not r["video_id"].startswith("flood") for r in remaining))
            yday_str = (store.now() - timedelta(days=1)).strftime("%Y-%m-%d")
            self.assertEqual(len(store.clips_for_date(yday_str)), 30)

    def test_below_threshold_nothing_to_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            today = store.now().replace(hour=10, minute=10, second=0, microsecond=0)
            self.add(store, "a", 19, today)
            self.assertIsNone(store.largest_batch_today())
            self.assertEqual(store.delete_largest_batch_today(), {"deleted": 0})
            self.assertEqual(store.today_count(), 19)

    def test_exactly_threshold_is_cleaned(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            today = store.now().replace(hour=10, minute=10, second=0, microsecond=0)
            self.add(store, "a", 20, today)
            self.assertEqual(store.delete_largest_batch_today()["deleted"], 20)
            self.assertEqual(store.today_count(), 0)

    def test_empty_db(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = self.make_store(tmp)
            self.assertIsNone(store.largest_batch_today())
            self.assertEqual(store.delete_largest_batch_today(), {"deleted": 0})


class AlertHistoryHealthTest(unittest.TestCase):
    def test_matched_keyword_filter_counts_and_attempt_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            store = Store(tmp / "stats.db", tmp / "snapshots")
            now = datetime(2026, 12, 26, 10, 0, tzinfo=SAIGON)
            clips = [Clip("a", "Clip A", ""), Clip("b", "Clip B", "Kênh B")]
            store.record_events(clips, now, ["cờ bạc", ""])
            store.record_events([Clip("c", "Clip C", "K")], now, ["cờ bạc"])
            rows = store.clips_for_date("2026-12-26", alerts_only=True)
            self.assertEqual([r["video_id"] for r in rows], ["a", "c"])
            self.assertEqual(rows[0]["matched_keyword"], "cờ bạc")
            self.assertEqual(store.keyword_counts(),
                             [{"keyword": "cờ bạc", "count": 2}])
            for _ in range(3):
                self.assertEqual(
                    [r["video_id"] for r in store.events_missing_channel()], ["a"])
                store.mark_channel_attempt("a")
            self.assertEqual(store.events_missing_channel(), [])

    def test_poll_health_and_migration(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            db = tmp / "stats.db"
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE events (id INTEGER PRIMARY KEY"
                         " AUTOINCREMENT, video_id TEXT NOT NULL,"
                         " title TEXT NOT NULL, channel TEXT NOT NULL"
                         " DEFAULT '', url TEXT NOT NULL DEFAULT '',"
                         " duration REAL, first_seen_at TEXT NOT NULL,"
                         " seen_date TEXT NOT NULL)")
            conn.commit(); conn.close()
            store = Store(db, tmp / "snapshots")  # migrates old schema
            now = datetime(2026, 12, 26, 10, 0, tzinfo=SAIGON)
            store.record_events([Clip("a", "A", "K")], now, ["x"])
            store.record_poll(now, "ok", entries=49)
            store.record_poll(now, "error", "boom")
            store.record_poll(now, "need_login", "dead")
            health = store.poll_health()
            self.assertEqual(health["consecutive_failed_polls"], 2)
            self.assertEqual(health["last_entries"], 0)
            self.assertIsNotNone(health["last_ok_poll_at"])


class YamlTest(unittest.TestCase):
    def test_config_yaml(self):
        import yaml

        cfg = yaml.safe_load((ROOT / "youtube_history" / "config.yaml").read_text())
        self.assertEqual(cfg["slug"], "youtube_history")
        self.assertEqual(str(cfg["version"]), "0.8.1")
        self.assertEqual(cfg["arch"], ["amd64"])
        self.assertTrue(cfg["ingress"])
        self.assertEqual(cfg["ingress_port"], 8099)
        self.assertTrue(cfg["ingress_stream"])
        self.assertTrue(cfg["homeassistant_api"])
        self.assertIn("/data/profile", cfg["backup_exclude"])
        self.assertIn("/data/cookies.txt", cfg["backup_exclude"])
        self.assertIn("/data/snapshots", cfg["backup_exclude"])
        self.assertNotIn("privileged", cfg)
        self.assertNotIn("host_network", cfg)
        self.assertNotIn("map", cfg)
        self.assertEqual(cfg["options"]["poll_minutes"], 10)
        self.assertEqual(cfg["options"]["history_depth"], 200)
        self.assertIn("poll_minutes", cfg["schema"])
        self.assertIn("history_depth", cfg["schema"])
        self.assertTrue(cfg["options"]["sensitive_alert_enabled"])
        self.assertIn("kinh dị", cfg["options"]["sensitive_keywords"])
        self.assertIn("18+", cfg["options"]["sensitive_keywords"])
        self.assertIn("ma sói", cfg["options"]["exclude_keywords"])
        self.assertEqual(cfg["schema"]["sensitive_keywords"], ["str"])
        self.assertEqual(cfg["schema"]["exclude_keywords"], ["str"])
        self.assertEqual(cfg["schema"]["sensitive_alert_enabled"], "bool")
        self.assertTrue(cfg["options"]["sensitive_alert_event_enabled"])
        self.assertTrue(cfg["options"]["sensitive_alert_notification_enabled"])
        self.assertFalse(cfg["options"]["clip_event_enabled"])

    def test_repository_yaml(self):
        import yaml

        repo = yaml.safe_load((ROOT / "repository.yaml").read_text())
        self.assertIn("name", repo)
        self.assertIn("url", repo)
        self.assertIn("maintainer", repo)


class I18nTest(unittest.TestCase):
    def test_translations_match_config_options(self):
        import yaml

        cfg = yaml.safe_load((ROOT / "youtube_history" / "config.yaml").read_text())
        options = set(cfg["options"].keys())
        for lang in ("en", "vi"):
            path = ROOT / "youtube_history" / "translations" / f"{lang}.yaml"
            data = yaml.safe_load(path.read_text())
            conf = data["configuration"]
            self.assertEqual(set(conf.keys()), options, lang)
            for opt, entry in conf.items():
                self.assertTrue(entry["name"].strip(), (lang, opt))
                self.assertTrue(entry["description"].strip(), (lang, opt))

    def test_panel_has_both_languages_and_toggle(self):
        html = (ROOT / "youtube_history" / "app" / "static" / "index.html").read_text()
        self.assertIn("vi: {", html)
        self.assertIn("en: {", html)
        self.assertIn('id="langVi"', html)
        self.assertIn('id="langEn"', html)
        self.assertIn("yh_lang", html)          # persisted choice
        self.assertIn("localStorage", html)
        # both dictionaries carry the same keys
        import re

        blocks = re.findall(r"^  (vi|en): \{(.*?)\n  \},", html, re.S | re.M)
        self.assertEqual([b[0] for b in blocks], ["vi", "en"])
        key_sets = [set(re.findall(r"^    (\w+):", b[1], re.M)) for b in blocks]
        self.assertEqual(key_sets[0], key_sets[1])
        self.assertGreater(len(key_sets[0]), 30)

    def test_readme_and_docs_bilingual(self):
        for rel in ("README.md", "youtube_history/DOCS.md"):
            text = (ROOT / rel).read_text()
            self.assertIn("## Tiếng Việt", text, rel)
            self.assertIn("## English", text, rel)
            self.assertIn("https://github.com/quangtienhn/Youtube-History", text, rel)


if __name__ == "__main__":
    unittest.main()
