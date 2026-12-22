"""v1.2 Ekman body-language tests on synthetic landmark fixtures.
Run: python3 -m unittest discover tests"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import body  # noqa: E402
import cues  # noqa: E402


def pose_frame(t, **over):
    lm = {
        "nose": [0.50, 0.30, 1], "left_ear": [0.44, 0.30, 1],
        "right_ear": [0.56, 0.30, 1], "mouth_left": [0.47, 0.36, 1],
        "mouth_right": [0.53, 0.36, 1],
        "left_shoulder": [0.38, 0.45, 1], "right_shoulder": [0.62, 0.45, 1],
        "left_elbow": [0.32, 0.62, 1], "right_elbow": [0.68, 0.62, 1],
        "left_wrist": [0.34, 0.78, 1], "right_wrist": [0.66, 0.78, 1],
        "left_hip": [0.42, 0.75, 1], "right_hip": [0.58, 0.75, 1],
    }
    lm.update(over)
    return {"t": t, "landmarks": lm}


def pose_track(seconds, step=0.2, mutate=None):
    frames, t = [], 0.0
    while t <= seconds:
        over = mutate(t) if mutate else {}
        frames.append(pose_frame(round(t, 2), **over))
        t += step
    return frames


def words(text, start=0.0, step=0.4):
    return [{"word": w, "start": start + i * step,
             "end": start + i * step + 0.35}
            for i, w in enumerate(text.split())]


class TestPartialShrug(unittest.TestCase):
    def test_one_shoulder_lifts(self):
        def mut(t):
            if 3.0 <= t <= 4.0:  # left shoulder rises alone
                return {"left_shoulder": [0.38, 0.38, 1]}
            return {}
        obs = body.partial_shrug_observations(pose_track(8, mutate=mut))
        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0]["category"], "Partial shrug")
        self.assertIn("contested", obs[0]["caveat"])

    def test_both_shoulders_no_shrug(self):
        def mut(t):
            if 3.0 <= t <= 4.0:
                return {"left_shoulder": [0.38, 0.38, 1],
                        "right_shoulder": [0.62, 0.38, 1]}
            return {}
        self.assertEqual(
            body.partial_shrug_observations(pose_track(8, mutate=mut)), [])


class TestHeadGestures(unittest.TestCase):
    def track(self, key, amp=10, cycles=3, dur=2.0):
        frames = []
        for i in range(41):
            t = i * 0.1
            v = amp * math.sin(2 * math.pi * cycles * t / dur) \
                if t <= dur else 0.0
            frames.append({"t": round(t, 2), key: round(v, 1)})
        return frames

    def test_shake_detected(self):
        events = body.head_gesture_events(self.track("yaw_deg"))
        shakes = [e for e in events if e["kind"] == "shake"]
        self.assertEqual(len(shakes), 1)
        self.assertGreaterEqual(shakes[0]["cycles"], 2)

    def test_nod_detected(self):
        events = body.head_gesture_events(self.track("pitch_deg"))
        self.assertTrue(any(e["kind"] == "nod" for e in events))

    def test_single_turn_not_a_gesture(self):
        frames = [{"t": i * 0.1, "yaw_deg": min(i * 2.0, 20.0)}
                  for i in range(30)]
        self.assertEqual(body.head_gesture_events(frames), [])


class TestFaceTouchAndDistancing(unittest.TestCase):
    def test_hand_to_nose(self):
        def mut(t):
            if 2.0 <= t <= 3.0:
                return {"right_wrist": [0.52, 0.31, 1]}  # at the nose
            return {}
        obs = body.face_touch_observations(pose_track(6, mutate=mut))
        self.assertEqual(len(obs), 1)
        self.assertIn("nose", obs[0]["detail"])

    def test_lean_back(self):
        def mut(t):
            if t >= 4.0:  # torso shrinks: shoulders+hips narrower
                return {"left_shoulder": [0.43, 0.45, 1],
                        "right_shoulder": [0.57, 0.45, 1],
                        "left_hip": [0.45, 0.75, 1],
                        "right_hip": [0.55, 0.75, 1]}
            return {}
        obs = body.distancing_observations(pose_track(8, mutate=mut))
        self.assertTrue(any("Leaning back" in o["title"] for o in obs))

    def test_arms_crossed_proxy(self):
        def mut(t):
            if 2.0 <= t <= 4.0:
                return {"left_wrist": [0.60, 0.60, 1],
                        "right_wrist": [0.40, 0.60, 1]}
            return {}
        obs = body.distancing_observations(pose_track(6, mutate=mut))
        self.assertTrue(any("Arms crossed" in o["title"] for o in obs))

    def test_still_body_no_distancing(self):
        self.assertEqual(
            body.distancing_observations(pose_track(6)), [])


class TestEyesAndSwallow(unittest.TestCase):
    def test_unblinking_stare(self):
        frames = [{"t": i * 0.2, "blink": 0.05, "gaze_center": 0.9}
                  for i in range(31)]  # 6 s, no blink
        obs = body.eye_observations(frames)
        stare = [o for o in obs if o["type"] == "intense_eye_contact"]
        self.assertEqual(len(stare), 1)
        self.assertIn("no reliable link", stare[0]["caveat"])

    def test_blink_flutter(self):
        frames = []
        for i in range(41):
            t = i * 0.1
            blink = 0.9 if i in (10, 13, 16, 19) else 0.05
            frames.append({"t": round(t, 2), "blink": blink,
                           "gaze_center": 0.3})
        obs = body.eye_observations(frames)
        self.assertTrue(any(o["type"] == "eye_flutter" for o in obs))

    def test_swallow_proxy_labelled(self):
        frames = [
            {"t": 0.0, "jaw": 0.30, "pitch_deg": 0.0, "blink": 0.1},
            {"t": 0.2, "jaw": 0.02, "pitch_deg": 4.0, "blink": 0.1},
            {"t": 1.0, "jaw": 0.02, "pitch_deg": 4.0, "blink": 0.1},
        ]
        obs = body.swallow_proxy_observations(frames)
        self.assertEqual(len(obs), 1)
        self.assertIn("proxy", obs[0]["title"].lower())
        self.assertIn("not measured", obs[0]["detail"])


class TestContradictions(unittest.TestCase):
    def shake_obs(self):
        return [{"type": "contradictory_head", "gesture": "shake",
                 "start": 1.0, "end": 2.5, "title": "Head shake",
                 "detail": "", "metric": "", "meaning": "", "caveat": ""}]

    def test_says_yes_head_shakes_no(self):
        w = words("yes absolutely I was there", start=0.8)
        obs = body.contradiction_observations(w, self.shake_obs())
        self.assertEqual(len(obs), 1)
        self.assertIn("Says yes", obs[0]["title"])
        self.assertTrue(obs[0]["contradiction"])

    def test_shake_without_affirmative_no_contradiction(self):
        w = words("the meeting started at nine in the morning", start=0.8)
        self.assertEqual(
            body.contradiction_observations(w, self.shake_obs()), [])

    def test_shrug_under_confident_claim(self):
        shrug = [{"type": "partial_shrug", "start": 1.0, "end": 2.0,
                  "title": "Partial shrug", "detail": "", "metric": "",
                  "meaning": "", "caveat": ""}]
        w = words("I definitely sent that email yesterday", start=0.6)
        obs = body.contradiction_observations(w, shrug)
        self.assertEqual(len(obs), 1)
        self.assertIn("definitely", obs[0]["detail"])

    def test_face_touch_after_question(self):
        touch = [{"type": "face_touch", "start": 12.5, "end": 13.5,
                  "title": "Hand to face", "detail": "", "metric": "",
                  "meaning": "", "caveat": ""}]
        w = words("I was at home all evening", start=12.0)
        obs = body.contradiction_observations(w, touch, question_end=11.0)
        self.assertEqual(len(obs), 1)
        self.assertIn("Right after the question", obs[0]["title"])


class TestHonestFraming(unittest.TestCase):
    def test_body_weight_low_and_verdict_fixed(self):
        self.assertLessEqual(cues.WEIGHTS["body_language"], 0.10)
        self.assertLessEqual(cues.WEIGHTS["contradiction"], 0.12)
        label, score, breakdown = cues.cue_load(
            {"body_language": 1.0, "contradiction": 1.0, "pitch": 0.0})
        self.assertEqual(breakdown["verdict"], "Truthfulness: Inconclusive")
        self.assertIn("not a probability of lying", breakdown["note"])

    def test_every_category_has_caveat(self):
        def mut(t):
            if 3.0 <= t <= 4.0:
                return {"left_shoulder": [0.38, 0.38, 1],
                        "right_wrist": [0.52, 0.31, 1]}
            return {}
        obs = body.body_observations(pose_track(8, mutate=mut), [])
        self.assertTrue(obs)
        for o in obs:
            self.assertTrue(o["caveat"])
            self.assertTrue(o["category"])
            self.assertNotIn("% chance", o["detail"] + o["meaning"])


if __name__ == "__main__":
    unittest.main()
