import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "youtube_history"))

from app.history import (
    Clip,
    detect_watched_events,
    has_snapshot_overlap,
    looks_like_auth_failure,
    parse_ytdlp_history,
    snapshot_debug,
    suspicious_snapshot,
    watched_split,
)

SAMPLE = {
    "_type": "playlist",
    "entries": [
        {"id": "aaa111", "title": "Clip A", "channel": "Kênh A", "duration": 123,
         "url": "https://www.youtube.com/watch?v=aaa111"},
        {"id": "bbb222", "title": "Clip B", "uploader": "Kênh B"},
        {"id": "aaa111", "title": "Clip A trùng"},
        {"title": "Thiếu id"},
        "không phải dict",
        {"id": "ccc333"},
    ],
}


class ParseTest(unittest.TestCase):
    def test_parse_playlist(self):
        clips = parse_ytdlp_history(json.dumps(SAMPLE))
        self.assertEqual([c.video_id for c in clips], ["aaa111", "bbb222", "ccc333"])
        self.assertEqual(clips[0].channel, "Kênh A")
        self.assertEqual(clips[0].duration, 123.0)
        self.assertEqual(clips[1].channel, "Kênh B")
        self.assertEqual(clips[1].url, "https://www.youtube.com/watch?v=bbb222")
        self.assertEqual(clips[2].title, "(không có tiêu đề / no title)")

    def test_parse_dict_input(self):
        self.assertEqual(len(parse_ytdlp_history(SAMPLE)), 3)

    def test_parse_empty(self):
        self.assertEqual(parse_ytdlp_history('{"entries": []}'), [])
        self.assertEqual(parse_ytdlp_history('{"entries": null}'), [])

    def test_parse_invalid(self):
        with self.assertRaises(ValueError):
            parse_ytdlp_history("not json")
        with self.assertRaises(ValueError):
            parse_ytdlp_history("[1,2,3]")


class OrderBasedDiffTest(unittest.TestCase):
    """v0.6.0: top-k moved clips are watched events (rewatches
    included), recorded in chronological (reverse top-k) order.
    Suffix must keep previous relative order, with unknown clips
    allowed only as a tail (depth widening)."""

    def clips(self, *ids):
        return [Clip(i, i.upper()) for i in ids]

    def ids(self, events):
        return [c.video_id for c in events]

    def watched(self, previous, *current_ids):
        return self.ids(detect_watched_events(previous, self.clips(*current_ids)))

    def test_first_poll_baseline(self):
        self.assertEqual(self.watched(None, "a", "b"), [])
        self.assertEqual(self.watched([], "a", "b"), [])
        self.assertIsNone(watched_split(None, self.clips("a")))

    def test_no_watch_no_events(self):
        self.assertEqual(self.watched(["a", "b", "c"], "a", "b", "c"), [])
        self.assertEqual(watched_split(["a", "b"], self.clips("a", "b")), 0)

    def test_one_rewatch_from_deep(self):
        # Watch c: it jumps to top. Recorded again as an event.
        self.assertEqual(self.watched(["a", "b", "c", "d"], "c", "a", "b", "d"),
                         ["c"])

    def test_new_clips_chronological_order(self):
        # Watch x then y: history top is y,x; events are x,y.
        self.assertEqual(self.watched(["b", "c"], "y", "x", "b", "c"),
                         ["x", "y"])

    def test_autoplay_sequence(self):
        # Autoplay x -> y -> z between polls.
        self.assertEqual(
            self.watched(["a", "b"], "z", "y", "x", "a", "b"),
            ["x", "y", "z"])

    def test_new_then_rewatch(self):
        # Watch new x, then rewatch c: top is c,x; events x,c.
        self.assertEqual(
            self.watched(["a", "b", "c", "d"], "c", "x", "a", "b", "d"),
            ["x", "c"])

    def test_rewatch_then_new(self):
        # Watch c, then new x: top is x,c; events c,x.
        self.assertEqual(
            self.watched(["a", "b", "c", "d"], "x", "c", "a", "b", "d"),
            ["c", "x"])

    def test_multiple_mixed_chronological(self):
        # Watch y, b (rewatch), x, d (rewatch): top d,x,b,y.
        self.assertEqual(
            self.watched(["a", "b", "c", "d"],
                         "d", "x", "b", "y", "a", "c"),
            ["y", "b", "x", "d"])

    def test_depth_truncation_drops_tail(self):
        # Depth 50: 3 new watches push the oldest 3 out of window.
        previous = [f"v{i}" for i in range(50)]
        current = ["z", "y", "x"] + previous[:47]
        self.assertEqual(self.watched(previous, *current), ["x", "y", "z"])

    def test_depth_widen_no_flood(self):
        # Regression 2026-12-25: depth 100 -> 200, older unknown
        # clips enter as a tail; nothing was watched.
        previous = [f"v{i}" for i in range(100)]
        current = [f"v{i}" for i in range(200)]
        self.assertEqual(self.watched(previous, *current), [])

    def test_depth_widen_with_watch(self):
        previous = [f"v{i}" for i in range(100)]
        current = ["new"] + [f"v{i}" for i in range(200)]
        self.assertEqual(self.watched(previous, *current), ["new"])
        # Rewatch deep clip while window widens.
        self.assertEqual(
            self.watched(["a", "b", "c"], "c", "a", "b", "old1", "old2"),
            ["c"])

    def test_depth_narrow(self):
        self.assertEqual(self.watched(["a", "b", "c", "d"], "x", "a", "b"),
                         ["x"])
        self.assertEqual(self.watched(["a", "b", "c", "d"], "a", "b"), [])

    def test_clip_deleted_from_history(self):
        # Delete b, watch nothing: suffix keeps order.
        self.assertEqual(self.watched(["a", "b", "c", "d"], "a", "c", "d"), [])
        # Delete b and watch d.
        self.assertEqual(self.watched(["a", "b", "c", "d"], "d", "a", "c"),
                         ["d"])

    def test_history_cleared_no_overlap_baseline_reset(self):
        self.assertEqual(self.watched(["old1", "old2"], "a", "b", "c"), [])
        self.assertIsNone(watched_split(["old"], self.clips("a", "b")))
        self.assertFalse(has_snapshot_overlap(["old1"], self.clips("a")))
        self.assertTrue(has_snapshot_overlap(["a", "old"], self.clips("x", "a")))
        self.assertFalse(has_snapshot_overlap(None, self.clips("a")))

    def test_order_restoring_rewatch_indistinguishable(self):
        # Documented limit: rewatching the top clip, or watching
        # b then a, restores previous order = looks like no watch.
        self.assertEqual(self.watched(["a", "b", "c"], "a", "b", "c"), [])
        # Watch b then x then a: smallest valid k=2 records x,a;
        # the b rewatch is indistinguishable from b never moving.
        self.assertEqual(
            self.watched(["a", "b", "c", "d"], "a", "x", "b", "c", "d"),
            ["x", "a"])

    def test_unknown_tail_not_watched(self):
        # Unknown clip below all known = older clip entering window.
        self.assertEqual(self.watched(["a"], "a", "x"), [])
        self.assertEqual(
            self.watched(["known1", "known2"],
                         "new1", "known1", "known2", "stranger"),
            ["new1"])


class SnapshotDebugTest(unittest.TestCase):
    def clips(self, *ids):
        return [Clip(i, f"Clip {i}") for i in ids]

    def test_watched_split(self):
        self.assertEqual(watched_split(["a", "b"], self.clips("x", "a", "y", "b")), 3)
        self.assertIsNone(watched_split(["a"], self.clips("x", "y")))
        self.assertIsNone(watched_split(None, self.clips("x")))
        self.assertIsNone(watched_split([], self.clips("x")))

    def test_recorded_at_column(self):
        previous = ["known1", "known2"]
        current = self.clips("new1", "known1", "known2", "stranger")
        watched = detect_watched_events(previous, current)
        debug = snapshot_debug(previous, current, watched,
                               "2026-12-25T15:04:41+07:00",
                               channels={"known1": "Kênh K"},
                               recorded_times={
                                   "new1": "2026-12-25T15:04:41+07:00",
                                   "known2": "2026-12-25T12:44:00+07:00"})
        self.assertEqual(debug["entries"], 4)
        self.assertEqual(debug["new_events"], 1)
        self.assertEqual(debug["previous_entries"], 2)
        self.assertEqual(debug["split_k"], 1)
        recorded = [h["recorded_at"] for h in debug["head"]]
        self.assertEqual(recorded, ["2026-12-25T15:04:41+07:00", None,
                                    "2026-12-25T12:44:00+07:00", None])
        self.assertNotIn("classification", debug["head"][0])
        self.assertEqual([h["position"] for h in debug["head"]], [1, 2, 3, 4])
        self.assertEqual(debug["head"][1]["channel"], "Kênh K")
        self.assertEqual(debug["head"][0]["video_id"], "new1")
        self.assertIn("duration", debug["head"][0])

    def test_rewatch_split(self):
        previous = ["a", "b", "c"]
        current = self.clips("c", "a", "b")
        watched = detect_watched_events(previous, current)
        debug = snapshot_debug(previous, current, watched, "t")
        self.assertEqual(debug["split_k"], 1)
        self.assertEqual([h["video_id"] for h in debug["head"]],
                         ["c", "a", "b"])

    def test_baseline_and_no_overlap(self):
        current = self.clips("a", "b")
        debug = snapshot_debug(None, current, [], "t")
        self.assertEqual([h["recorded_at"] for h in debug["head"]],
                         [None, None])
        self.assertIsNone(debug["split_k"])
        debug = snapshot_debug(["old"], current, [], "t")
        self.assertEqual([h["recorded_at"] for h in debug["head"]],
                         [None, None])

    def test_head_capped_at_15(self):
        current = self.clips(*[f"v{i}" for i in range(30)])
        debug = snapshot_debug(None, current, [], "t")
        self.assertEqual(len(debug["head"]), 15)
        self.assertEqual(debug["entries"], 30)


class SuspiciousSnapshotTest(unittest.TestCase):
    def test_zero_entries_always_suspicious(self):
        self.assertIsNotNone(suspicious_snapshot(None, 0))
        self.assertIsNotNone(suspicious_snapshot([], 0))
        self.assertIsNotNone(suspicious_snapshot([f"v{i}" for i in range(49)], 0))

    def test_drastic_shrink_suspicious(self):
        previous = [f"v{i}" for i in range(49)]  # depth 50 install
        self.assertIsNotNone(suspicious_snapshot(previous, 24))
        self.assertIsNotNone(suspicious_snapshot(previous, 10))

    def test_normal_shrink_and_growth_ok(self):
        previous = [f"v{i}" for i in range(49)]
        self.assertIsNone(suspicious_snapshot(previous, 49))
        self.assertIsNone(suspicious_snapshot(previous, 25))  # >= half
        self.assertIsNone(suspicious_snapshot(previous, 30))
        self.assertIsNone(suspicious_snapshot(previous, 200))

    def test_small_previous_snapshot_not_guarded_by_ratio(self):
        self.assertIsNone(suspicious_snapshot([f"v{i}" for i in range(19)], 2))
        self.assertIsNone(suspicious_snapshot(None, 5))
        self.assertIsNone(suspicious_snapshot([], 5))


class AuthFailureTest(unittest.TestCase):
    def test_auth_patterns(self):
        self.assertTrue(looks_like_auth_failure(
            "ERROR: [youtube] Sign in to confirm you're not a bot", 1))
        self.assertTrue(looks_like_auth_failure(
            "WARNING: The provided YouTube account cookies are no longer valid", 1))
        self.assertTrue(looks_like_auth_failure("LOGIN_REQUIRED", 1))

    def test_non_auth(self):
        self.assertFalse(looks_like_auth_failure("ERROR: Unable to download webpage", 1))
        self.assertFalse(looks_like_auth_failure("Sign in to confirm", 0))


if __name__ == "__main__":
    unittest.main()
