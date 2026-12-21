"""Unit tests on synthetic fixtures. Run: python3 -m unittest discover tests"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import analyze  # noqa: E402
import cues  # noqa: E402
import digest  # noqa: E402
import report  # noqa: E402


def words(text, start=0.0, step=0.4):
    return [{"word": w, "start": start + i * step,
             "end": start + i * step + 0.35}
            for i, w in enumerate(text.split())]


class TestTranscriptCues(unittest.TestCase):
    def test_repeated_phrase(self):
        obs = cues.transcript_observations(
            words("you could you could you could have a system"))
        reps = [o for o in obs if o["type"] == "repetition"]
        self.assertEqual(len(reps), 1)
        self.assertIn("3x", reps[0]["metric"])

    def test_repeated_word(self):
        obs = cues.transcript_observations(words("that that that has"))
        self.assertTrue(any(o["type"] == "repetition" for o in obs))

    def test_filled_pause_and_caveat(self):
        obs = cues.transcript_observations(words("well um I think so"))
        filled = [o for o in obs if o["type"] == "filled_pause"]
        self.assertEqual(len(filled), 1)
        self.assertTrue(all(o["caveat"] for o in obs))

    def test_clean_speech_no_repetition(self):
        obs = cues.transcript_observations(
            words("the committee published its report on Tuesday morning"))
        self.assertEqual([o for o in obs if o["type"] == "repetition"], [])


class TestPitch(unittest.TestCase):
    def track(self):
        base = [{"t": i * 0.1, "hz": 110.0} for i in range(50)]
        jump = [{"t": 5.0 + i * 0.1, "hz": 160.0} for i in range(6)]
        tail = [{"t": 5.6 + i * 0.1, "hz": 112.0} for i in range(20)]
        return base + jump + tail

    def test_baseline_and_jump(self):
        stats = cues.pitch_stats(self.track())
        self.assertAlmostEqual(stats["baseline_hz"], 110.0, delta=3)
        obs = cues.pitch_observations(self.track(), stats["baseline_hz"])
        self.assertEqual(len(obs), 1)
        self.assertIn("%", obs[0]["metric"])

    def test_no_jump_when_flat(self):
        flat = [{"t": i * 0.1, "hz": 110.0} for i in range(60)]
        self.assertEqual(cues.pitch_observations(flat, 110.0), [])


class TestPausesAndFace(unittest.TestCase):
    def test_long_pause(self):
        obs = cues.pause_observations(
            [{"start": 1.0, "end": 1.3}, {"start": 3.0, "end": 5.0}])
        self.assertEqual(len(obs), 1)
        self.assertIn("2.0 s", obs[0]["metric"])

    def test_brow_raise(self):
        track = [{"t": i * 0.2, "brow": 0.1, "roll_deg": 0.0}
                 for i in range(10)]
        track += [{"t": 2.0 + i * 0.2, "brow": 0.8, "roll_deg": 1.0}
                  for i in range(4)]
        obs = cues.face_observations(track)
        self.assertTrue(any(o["type"] == "brow_raise" for o in obs))


class TestCueLoad(unittest.TestCase):
    def test_bands_and_weights(self):
        self.assertEqual(cues.cue_load({"pitch": 0.0})[0], "Low")
        self.assertEqual(cues.cue_load({"pitch": 0.5})[0], "Moderate")
        label, score, breakdown = cues.cue_load(
            {"pitch": 1.0, "repetition": 1.0, "immediacy": 1.0})
        self.assertEqual((label, score), ("Elevated", 1.0))
        self.assertEqual(breakdown["verdict"], cues.VERDICT)

    def test_never_a_lie_probability(self):
        label, score, breakdown = cues.cue_load({"pitch": 1.0})
        blob = json.dumps(breakdown).lower()
        self.assertIn("not a probability of lying", blob)


class TestDisclaimerAndStripping(unittest.TestCase):
    def test_disclaimer_verbatim_parts(self):
        for phrase in ["does not detect lies", "54%", "hiring",
                       "education and entertainment only"]:
            self.assertIn(phrase, cues.DISCLAIMER)
        self.assertEqual(cues.VERDICT, "Truthfulness: Inconclusive")

    def test_strip_lie_percentage(self):
        cleaned, note = cues.strip_lie_percentages(
            "He repeated words. There is an 87% chance he is lying. "
            "Pitch rose.")
        self.assertNotIn("87%", cleaned)
        self.assertIn("removed", note)
        self.assertIn("repeated", cleaned)


class TestDigestImport(unittest.TestCase):
    def analysis(self):
        return {"duration": 30, "transcript": "um you could you could",
                "metrics": None, "pitch": None,
                "response_latency_seconds": None,
                "cue_load": {"label": "Low", "score": 0.1,
                             "components": {"repetition": 0.5},
                             "breakdown": {}},
                "observations": []}

    def test_digest_has_rules_and_rubric(self):
        d = digest.build_digest(self.analysis())
        self.assertIn("Never output a percentage", d)
        self.assertIn("logical_structure", d)
        self.assertIn(cues.VERDICT, d)

    def test_import_merges_and_strips(self):
        reply = json.dumps({
            "cbca": {"logical_structure": {"score": 1, "evidence": "um"}},
            "verbal_components": {"immediacy": 0.8, "detail": 0.7},
            "summary": "92% chance of lying. Cues cluster early."})
        a = digest.import_reply(self.analysis(), reply, "claude")
        self.assertNotIn("92%", a["scorecard"]["summary"])
        self.assertIn(cues.VERDICT, a["scorecard"]["summary"])
        self.assertIn("immediacy", a["cue_load"]["components"])


class TestAudioHelpers(unittest.TestCase):
    def test_quiet_intervals_and_peaks(self):
        rate = 16000
        loud = [0.5] * rate
        quiet = [0.0] * rate
        peaks, intervals = analyze.peaks_and_quiet(rate, loud + quiet + loud)
        self.assertEqual(len(peaks), 30)
        self.assertEqual(len(intervals), 1)
        self.assertAlmostEqual(intervals[0]["start"], 1.0, delta=0.15)

    def test_autocorr_pitch_on_tone(self):
        import math
        rate = 16000
        samples = [0.4 * math.sin(2 * math.pi * 120 * i / rate)
                   for i in range(rate * 2)]
        track = analyze.pitch_autocorr(rate, samples)
        self.assertTrue(track)
        median = sorted(p["hz"] for p in track)[len(track) // 2]
        self.assertAlmostEqual(median, 120, delta=12)

    def test_transcript_import_srt(self):
        import tempfile
        srt = ("1\n00:00:01,000 --> 00:00:03,000\n"
               "you could you could\n")
        with tempfile.NamedTemporaryFile("w", suffix=".srt",
                                         delete=False) as f:
            f.write(srt)
            path = f.name
        words_, text, approx = analyze.import_transcript(path)
        self.assertEqual(len(words_), 4)
        self.assertFalse(approx)


class TestReport(unittest.TestCase):
    def test_report_has_disclaimer_and_watermark(self):
        a = {"verdict": cues.VERDICT, "transcript": "hello",
             "cue_load": {"label": "Low",
                          "breakdown": {"used": {"pitch": {
                              "deviation": 0.1, "weight": 0.21}}}},
             "observations": [], "scorecards": []}
        page = report.build_html(a)
        self.assertIn("NOT A LIE DETECTOR", page)
        self.assertIn("does not detect lies", page)
        self.assertIn(cues.VERDICT, page)


if __name__ == "__main__":
    unittest.main()
