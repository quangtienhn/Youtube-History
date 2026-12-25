"""Poller snapshot-poisoning guard + recorded-at column.

aiohttp is not installed in the test environment; poller.py only
needs it for channel oEmbed fetches, which these tests never trigger
(entries carry channels), so a stub module is enough to import it.
"""
import asyncio
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "youtube_history"))

if "aiohttp" not in sys.modules:
    stub = types.ModuleType("aiohttp")
    stub.ClientSession = object
    stub.ClientTimeout = lambda **kw: None  # noqa: E731
    sys.modules["aiohttp"] = stub

from app.config import Config  # noqa: E402
from app.poller import Poller  # noqa: E402
from app.store import Store  # noqa: E402


def history_json(*ids):
    return json.dumps({"entries": [
        {"id": i, "title": f"Clip {i}", "channel": "Kênh"} for i in ids
    ]})


class PollerGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        data = Path(self.tmp.name)
        (data / "cookies.txt").write_text("# cookies\n", encoding="utf-8")
        cfg = Config(data_dir=data, history_depth=50,
                     sensitive_alert_enabled=False)
        self.store = Store(data / "stats.db", data / "snapshots")
        self.poller = Poller(cfg, self.store, browser=None)
        self.feed = history_json()

    def tearDown(self):
        self.tmp.cleanup()

    def poll(self, feed):
        self.feed = feed

        async def fake_ytdlp():
            return 0, self.feed, ""

        self.poller._run_ytdlp = fake_ytdlp
        return asyncio.run(self.poller.poll_once("manual"))

    def ids(self, n, prefix="v"):
        return [f"{prefix}{i}" for i in range(n)]

    def test_zero_entry_poll_keeps_snapshot(self):
        base = self.ids(49)
        result = self.poll(history_json(*base))
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["baseline"])

        result = self.poll(history_json())
        self.assertEqual(result["status"], "suspicious_entries")
        self.assertEqual(result["entries"], 0)
        self.assertEqual(result["previous_entries"], 49)
        self.assertEqual(self.store.latest_snapshot_ids(), base)
        self.assertEqual(self.store.today_count(), 0)
        # Session state untouched by the rejected poll.
        self.assertEqual(self.store.get_state("session_state"), "OK")

        # Next healthy poll diffs against the last good snapshot.
        result = self.poll(history_json("new1", *base[:48]))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["new_events"], 1)

    def test_drastic_shrink_keeps_snapshot(self):
        base = self.ids(49)
        self.poll(history_json(*base))
        result = self.poll(history_json(*base[:10]))
        self.assertEqual(result["status"], "suspicious_entries")
        self.assertEqual(self.store.latest_snapshot_ids(), base)
        result = self.poll(history_json("new1", *base[:48]))
        self.assertEqual(result["new_events"], 1)

    def test_normal_shrink_and_growth_record(self):
        base = self.ids(49)
        self.poll(history_json(*base))
        # 49 -> 30 (>= half) with a new clip on top: records.
        result = self.poll(history_json("new1", *base[:29]))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["new_events"], 1)
        # Growth back up records too.
        result = self.poll(history_json("new2", "new1", *base[:47]))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["new_events"], 1)

    def test_empty_previous_snapshot_is_baseline_not_swallow(self):
        self.store.save_snapshot([], self.store.now())
        self.assertEqual(self.store.latest_snapshot_ids(), [])
        result = self.poll(history_json(*self.ids(30)))
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["baseline"])
        self.assertEqual(result["new_events"], 0)
        self.assertEqual(len(self.store.latest_snapshot_ids()), 30)

    def test_rewatch_recorded_again_in_watch_order(self):
        base = self.ids(49)
        self.poll(history_json(*base))
        # Watch new1, then rewatch deep v10, then new2.
        rest = [i for i in base if i != "v10"]
        result = self.poll(history_json("new2", "v10", "new1", *rest[:46]))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["new_events"], 3)
        today = self.store.clips_for_date(
            self.store.now().strftime("%Y-%m-%d"))
        self.assertEqual([c["video_id"] for c in today],
                         ["new1", "v10", "new2"])
        # Rewatch v10 again next interval: duplicate video_id event.
        rest2 = [i for i in ["new2", "v10", "new1"] + rest[:46] if i != "v10"]
        result = self.poll(history_json("v10", *rest2[:48]))
        self.assertEqual(result["new_events"], 1)
        today = self.store.clips_for_date(
            self.store.now().strftime("%Y-%m-%d"))
        self.assertEqual([c["video_id"] for c in today],
                         ["new1", "v10", "new2", "v10"])

    def test_snapshot_head_recorded_at(self):
        base = self.ids(49)
        result = self.poll(history_json(*base))
        head = result["snapshot_debug"]["head"]
        # Baseline clips have no recorded event yet.
        self.assertTrue(all(h["recorded_at"] is None for h in head))
        result = self.poll(history_json("new1", *base[:48]))
        head = result["snapshot_debug"]["head"]
        self.assertEqual(head[0]["video_id"], "new1")
        self.assertEqual(head[0]["recorded_at"], result["at"])
        self.assertIsNone(head[1]["recorded_at"])
        # Next poll, no watches: new1 keeps its recording poll time.
        result2 = self.poll(history_json("new1", *base[:48]))
        head2 = result2["snapshot_debug"]["head"]
        self.assertEqual(result2["new_events"], 0)
        self.assertEqual(head2[0]["recorded_at"], result["at"])


if __name__ == "__main__":
    unittest.main()


class PollScheduleToggleTest(unittest.TestCase):
    def _poller(self, enabled):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name)
        cfg = Config(data_dir=data, poll_minutes=10,
                     poll_schedule=["00:00-23:59=5"],
                     poll_schedule_enabled=enabled)
        store = Store(data / "stats.db", data / "snapshots")
        return Poller(cfg, store, browser=None)

    def test_enabled_uses_frames(self):
        poller = self._poller(True)
        status = poller.schedule_status()
        self.assertTrue(status["schedule_active"])
        self.assertEqual(status["current_interval_minutes"], 5)

    def test_disabled_uses_fixed_and_keeps_frames_saved(self):
        poller = self._poller(False)
        status = poller.schedule_status()
        self.assertFalse(status["schedule_active"])
        self.assertEqual(status["current_interval_minutes"], 10)
        # Frames remain in config for re-enabling.
        self.assertEqual(poller.cfg.poll_schedule, ["00:00-23:59=5"])
