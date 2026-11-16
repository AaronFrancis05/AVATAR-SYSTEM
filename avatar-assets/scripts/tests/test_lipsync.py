"""Tests for scripts/blender/lib/lipsync.py (prompt M5). Plain Python:

    python -m unittest discover -s scripts/tests
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender" / "lib"))
import conventions as cv  # noqa: E402
import lipsync as ls  # noqa: E402

TABLE = ls.load_table()


def sapi(events):
    """sapi_timings.ps1 output from (start, duration, ARPAbet name) triples."""
    ids = {name: code for code, name in ls.SAPI_US.items()}
    return {"phonemes": [{"start": s, "duration": d, "ids": [ids[n]]} for s, d, n in events]}


class Table(unittest.TestCase):
    def test_every_viseme_has_sounds(self):
        for kind in ("arpabet", "letters"):
            used = set(TABLE[kind].values()) - {"next"}
            if kind == "letters":
                used.add("sil")  # text gets its rests from punctuation, not a letter
            self.assertEqual(used, set(cv.VISEMES_15), kind)

    def test_every_sapi_phone_is_mapped(self):
        for name in ls.SAPI_US.values():
            self.assertIn(name, TABLE["arpabet"], name)


class Sapi(unittest.TestCase):
    def test_clinic(self):
        # "clinic" as Windows' voice reports it: k l ih n ih k
        seg = ls.from_sapi(sapi([(0, 60, "k"), (60, 50, "l"), (110, 70, "ih"), (180, 60, "n"), (240, 80, "ih"), (320, 70, "k")]), TABLE)
        self.assertEqual([v for _, _, v in seg], ["kk", "nn", "ih", "nn", "ih", "kk"])
        self.assertEqual(seg[0][0], 0)
        self.assertEqual(seg[-1][1], 390)

    def test_h_takes_the_next_shape_and_merges(self):
        seg = ls.from_sapi(sapi([(0, 100, "_"), (100, 50, "h"), (150, 120, "eh"), (270, 60, "l")]), TABLE)
        self.assertEqual([(s, v) for s, _, v in seg], [(0, "sil"), (100, "E"), (270, "nn")])

    def test_raw_characters_still_read(self):
        event = {"phonemes": [{"start": 0, "duration": 100, "ipa": chr(26)}, {"start": 100, "duration": 80, "ipa": chr(10)}]}
        self.assertEqual([v for _, _, v in ls.from_sapi(event, TABLE)], ["aa"])


class Text(unittest.TestCase):
    def test_luganda_digraphs_and_long_vowels(self):
        units = ls.text_units("Nnyabo, ng'ombe", TABLE)
        visemes = [v for v, _ in units if v]
        self.assertEqual(visemes[:4], ["nn", "nn", "aa", "PP"])  # n, ny, a, b
        self.assertIn(("nn", "consonant"), units)  # ng'
        self.assertIn(("sil", "comma"), units)
        self.assertEqual(ls.text_units("baana", TABLE)[1], ("aa", "long_vowel"))

    def test_swahili(self):
        visemes = [v for _, _, v in ls.from_text("Habari, karibu sana.", TABLE, 0.0, 1500.0)]
        self.assertEqual(visemes[:4], ["aa", "PP", "aa", "RR"])  # h takes the a after it, then merges

    def test_spread_fills_the_voiced_span(self):
        seg = ls.from_text("karibu sana", TABLE, 200.0, 1400.0)
        self.assertAlmostEqual(seg[0][0], 200.0)
        self.assertAlmostEqual(seg[-1][1], 1400.0)
        for (_, end, _), (start, _, _) in zip(seg, seg[1:]):
            self.assertAlmostEqual(end, start)
        vowel = [e - s for s, e, v in seg if v == "aa"]
        consonant = [e - s for s, e, v in seg if v == "kk"]
        self.assertGreater(min(vowel), max(consonant))


class Align(unittest.TestCase):
    def test_missing_pause_joins_the_short_phrase(self):
        # "Hujambo, karibu kwenye kliniki. Ninaweza ...": the voice read the comma straight through
        parts = ls.phrases(ls.text_units("Hujambo, karibu kwenye kliniki. Ninaweza kukusaidia vipi leo?", TABLE))
        paired = ls.align(parts, [(30, 2250), (2950, 5620)])
        self.assertEqual(len(paired), 2)
        self.assertEqual(len(paired[0][0]), len(parts[0]) + len(parts[1]))

    def test_extra_pause_joins_the_closest_stretches(self):
        parts = ls.phrases(ls.text_units("Gyebale ko, tukwanirizza.", TABLE))
        paired = ls.align(parts, [(0, 500), (520, 900), (1300, 2500)])
        self.assertEqual([chunk for _, chunk in paired], [(0, 900), (1300, 2500)])

    def test_each_phrase_starts_its_stretch(self):
        seg = ls.from_text("Gyebale ko, tukwanirizza mu ddwaliro.", TABLE, 130, 2770, [(130, 900), (1120, 2770)])
        starts = [s for s, _, v in seg if v != "sil"]
        self.assertAlmostEqual(starts[0], 130)
        self.assertIn(1120, [round(s) for s in starts])


class Weights(unittest.TestCase):
    SEG = [(0, 200, "aa"), (200, 230, "PP"), (230, 400, "oh"), (400, 600, "E")]

    def test_every_segment_peaks(self):
        for start, end, viseme in self.SEG:
            self.assertAlmostEqual(ls.weights(self.SEG, (start + end) / 2).get(viseme), 1.0)

    def test_cross_fade_adds_to_one(self):
        for t in range(380, 421, 2):  # oh into E: the jaw never closes between two vowels
            w = ls.weights(self.SEG, t)
            self.assertAlmostEqual(w.get("oh", 0) + w.get("E", 0), 1.0, places=6)

    def test_short_sound_fade_is_clamped(self):
        # PP lasts 30 ms: its fades are 15 ms each side, so aa is fully on until 185 ms
        self.assertAlmostEqual(ls.weights(self.SEG, 185).get("aa"), 1.0)
        self.assertAlmostEqual(ls.weights(self.SEG, 215).get("PP"), 1.0)

    def test_rest_moves_nothing(self):
        self.assertEqual(ls.weights([(0, 100, "sil")], 50), {})


class Articulate(unittest.TestCase):
    FLAT = {**TABLE, "peak": {}}  # peaks at 1, to read the coarticulation alone
    # "a-k-a-p-a": a tongue consonant, then a lip closure
    SEG = [(0, 200, "aa"), (200, 280, "kk"), (280, 480, "aa"), (480, 560, "PP"), (560, 760, "aa")]

    def test_lips_still_close_fully(self):
        self.assertAlmostEqual(ls.articulate(self.SEG, 520, self.FLAT).get("PP"), 1.0)

    def test_tongue_consonant_keeps_the_vowel(self):
        w = ls.articulate(self.SEG, 240, self.FLAT)
        d = TABLE["dominance"]["kk"]
        self.assertAlmostEqual(w["kk"], d)
        self.assertAlmostEqual(w["aa"], 1 - d)

    def test_weights_still_add_to_one_through_a_consonant(self):
        for t in range(150, 330, 5):
            self.assertAlmostEqual(sum(ls.articulate(self.SEG, t, self.FLAT).values()), 1.0, places=6)

    def test_cluster_reaches_the_vowel_two_sounds_away(self):
        seg = [(0, 80, "kk"), (80, 140, "nn"), (140, 340, "ih")]  # "cl-i"
        self.assertGreater(ls.articulate(seg, 40, self.FLAT).get("ih", 0), 0.5)

    def test_quiet_vowel_opens_less(self):
        loud = ls.articulate(self.SEG, 100, TABLE, lambda t: 1.0)["aa"]
        quiet = ls.articulate(self.SEG, 100, TABLE, lambda t: 0.0)["aa"]
        self.assertAlmostEqual(quiet / loud, ls.LOUD_FLOOR)

    def test_smoothing_keeps_time_and_lip_closures(self):
        pulse = [0.0] * 10 + [1.0] * 3 + [0.0] * 10
        out = ls.smooth_tracks({"aa": pulse, "PP": pulse}, 1000 / 30)
        peak = max(range(len(out["aa"])), key=lambda i: out["aa"][i])
        self.assertEqual(peak, 11)  # centred on the pulse: zero-phase
        self.assertLess(max(out["aa"]), 1.0)
        self.assertEqual(max(out["PP"]), 1.0)


class Voiced(unittest.TestCase):
    def test_finds_speech_between_silence(self):
        rate = 1000
        samples = [0.0] * 300 + [0.5, -0.5] * 250 + [0.0] * 200
        start, end = ls.voiced_span(samples, rate)
        self.assertAlmostEqual(start, 300)
        self.assertAlmostEqual(end, 800)


if __name__ == "__main__":
    unittest.main()
