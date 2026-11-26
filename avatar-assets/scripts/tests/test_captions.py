"""Tests for scripts/blender/lib/captions.py (FR-VID-03). Plain Python:

    python -m unittest discover -s scripts/tests
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender" / "lib"))
import captions as cc  # noqa: E402


class Captions(unittest.TestCase):
    def test_sentences_become_cues_and_long_ones_split_at_commas(self):
        script = ("Welcome to Kampala Road Clinic. We open at 8:00 on weekdays, at 9:00 on Saturdays, "
                  "and we stay closed on Sundays and public holidays so the staff can rest.")
        cues = cc.cues_text(script)
        self.assertEqual(cues[0], "Welcome to Kampala Road Clinic.")
        self.assertTrue(all(len(c) <= cc.CUE for c in cues))
        self.assertEqual(" ".join(cues), " ".join(script.split()))  # nothing lost or reordered

    def test_a_word_longer_than_a_cue_is_still_cut(self):
        cues = cc.cues_text("x" * 200)
        self.assertTrue(all(len(c) <= cc.CUE for c in cues))
        self.assertEqual("".join(cues), "x" * 200)

    def test_cues_fill_the_voiced_span_in_order_without_gaps(self):
        cues = cc.timed("Oli otya? Nkuyambe ntya leero?", 200, 2600)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0][0], 200)
        self.assertAlmostEqual(cues[-1][1], 2600)
        self.assertEqual(cues[0][1], cues[1][0])

    def test_webvtt_has_header_stamps_and_at_most_two_lines(self):
        text = cc.webvtt(cc.timed("A short line. " + "word " * 15, 0, 65_000))
        self.assertTrue(text.startswith("WEBVTT\n"))
        self.assertIn("00:00:00.000 --> ", text)
        self.assertIn("00:01:05.000", text)
        for block in text.split("\n\n")[1:]:
            body = block.split("\n")[2:]
            self.assertLessEqual(len([b for b in body if b]), 2)
            self.assertTrue(all(len(b) <= cc.LINE for b in body))

    def test_empty_script_gives_no_cues(self):
        self.assertEqual(cc.timed("   ", 0, 1000), [])


if __name__ == "__main__":
    unittest.main()
