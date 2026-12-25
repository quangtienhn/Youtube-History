import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "youtube_history"))

from app.history import (
    Clip,
    boundary_index,
    detect_new_events,
    has_snapshot_overlap,
    looks_like_auth_failure,
    parse_ytdlp_history,
    snapshot_debug,
    suspicious_snapshot,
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


class BoundaryDiffTest(unittest.TestCase):
    """History is newest-first; new events are unknown clips before
    the deepest known clip (the boundary)."""

    def clips(self, *ids):
        return [Clip(i, i.upper()) for i in ids]

    def ids(self, events):
        return [c.video_id for c in events]

    def test_baseline_no_events(self):
        self.assertEqual(detect_new_events(None, self.clips("a", "b")), [])
        self.assertEqual(detect_new_events([], self.clips("a", "b")), [])

    def test_new_clips_on_top(self):
        events = detect_new_events(["b", "c"], self.clips("x", "y", "b", "c"))
        self.assertEqual(self.ids(events), ["x", "y"])

    def test_depth_widen_no_flood(self):
        # Regression 2026-12-25: depth 100 -> 200 must not record the
        # ~90 older clips that newly enter the window.
        previous = [f"v{i}" for i in range(100)]
        current = self.clips(*[f"v{i}" for i in range(200)])
        self.assertEqual(detect_new_events(previous, current), [])

    def test_depth_widen_with_one_new_on_top(self):
        previous = [f"v{i}" for i in range(100)]
        current = self.clips("new", *[f"v{i}" for i in range(200)])
        self.assertEqual(self.ids(detect_new_events(previous, current)), ["new"])

    def test_depth_narrow_normal(self):
        events = detect_new_events(["a", "b", "c", "d"], self.clips("x", "a", "b"))
        self.assertEqual(self.ids(events), ["x"])

    def test_rewatch_on_top_not_counted(self):
        # Rewatched "c" jumps to the top but is in the previous snapshot.
        events = detect_new_events(["a", "b", "c"], self.clips("c", "a", "b"))
        self.assertEqual(events, [])

    def test_new_plus_rewatch_mix(self):
        # New "x" on top, then rewatched "c": only "x" counts. "y" sits
        # below the deepest known clip ("a"), so it is treated as an
        # older clip entering the window, not a new event.
        events = detect_new_events(["a", "b", "c"], self.clips("x", "c", "a", "y"))
        self.assertEqual(self.ids(events), ["x"])

    def test_new_buried_under_rewatched_known(self):
        # Regression 2026-12-25: new "x" opened, then known "c"
        # rewatched jumps above it. The old prefix rule stopped at "c"
        # and missed "x" forever; the boundary ("b", deepest known)
        # still counts it.
        events = detect_new_events(["a", "b", "c"], self.clips("c", "x", "a", "b"))
        self.assertEqual(self.ids(events), ["x"])

    def test_interleaved_new_and_known(self):
        # Autoplay interleaving: several new clips mixed with rewatched
        # known ones, all above the deepest known clip.
        events = detect_new_events(
            ["a", "b", "c", "d"],
            self.clips("d", "x", "b", "y", "a", "c", "old-tail"),
        )
        self.assertEqual(self.ids(events), ["x", "y"])

    def test_single_known_rewatch_tradeoff(self):
        # Accepted trade-off: previous snapshot had one clip, rewatched
        # after a new one -> boundary is index 0, new clip missed
        # rather than risk flooding old clips on depth widening.
        events = detect_new_events(["a"], self.clips("a", "x"))
        self.assertEqual(events, [])

    def test_no_overlap_baseline_reset(self):
        events = detect_new_events(["old1", "old2"], self.clips("a", "b", "c"))
        self.assertEqual(events, [])
        self.assertFalse(has_snapshot_overlap(["old1"], self.clips("a")))
        self.assertTrue(has_snapshot_overlap(["a", "old"], self.clips("x", "a")))
        self.assertFalse(has_snapshot_overlap(None, self.clips("a")))

    def test_no_change_no_events(self):
        self.assertEqual(detect_new_events(["a", "b"], self.clips("a", "b")), [])


class SnapshotDebugTest(unittest.TestCase):
    def clips(self, *ids):
        return [Clip(i, f"Clip {i}") for i in ids]

    def test_boundary_index(self):
        self.assertEqual(boundary_index(["a", "b"], self.clips("x", "a", "y", "b")), 3)
        self.assertEqual(boundary_index(["a"], self.clips("x", "y")), -1)
        self.assertEqual(boundary_index(None, self.clips("x")), -1)
        self.assertEqual(boundary_index([], self.clips("x")), -1)

    def test_classification_new_known_below(self):
        previous = ["known1", "known2"]
        current = self.clips("new1", "known1", "known2", "stranger")
        new = detect_new_events(previous, current)
        debug = snapshot_debug(previous, current, new, "2026-12-25T15:04:41+07:00",
                               channels={"known1": "Kênh K"})
        self.assertEqual(debug["entries"], 4)
        self.assertEqual(debug["new_events"], 1)
        self.assertEqual(debug["previous_entries"], 2)
        self.assertEqual(debug["boundary_index"], 2)
        self.assertEqual(debug["boundary_position"], 3)
        classes = [h["classification"] for h in debug["head"]]
        self.assertEqual(classes, ["new", "known", "known", "unknown_below_boundary"])
        self.assertEqual([h["position"] for h in debug["head"]], [1, 2, 3, 4])
        self.assertEqual(debug["head"][1]["channel"], "Kênh K")
        self.assertEqual(debug["head"][0]["video_id"], "new1")

    def test_baseline_and_no_overlap(self):
        current = self.clips("a", "b")
        debug = snapshot_debug(None, current, [], "t")
        self.assertEqual([h["classification"] for h in debug["head"]],
                         ["baseline", "baseline"])
        self.assertIsNone(debug["boundary_position"])
        debug = snapshot_debug(["old"], current, [], "t")
        self.assertEqual([h["classification"] for h in debug["head"]],
                         ["no_overlap", "no_overlap"])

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
