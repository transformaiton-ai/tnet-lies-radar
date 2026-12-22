"""Lies Radar body language: Ekman / "Lie to Me" categories, measured.

Deterministic, standard library only. Input is landmark tracks produced
locally by MediaPipe (see analyze.py); this module never sees pixels.

Categories (Royal's list, Dec 22 2026, inspired by Dr. Paul Ekman's
research as popularised by "Lie to Me"):
  1. partial_shrug        one shoulder lifts while the other stays
  2. contradictory_head   head shakes "no" / nods "yes" (oscillation);
                          the contradiction engine pairs it with words
  3. face_touch           hand to nose / ear / neck area (self-soothing)
  4. distancing           lean back, torso turn, arms crossed (proxies;
                          an object barrier cannot be detected — stated)
  5. intense_eye_contact  long unblinking, centred gaze
  6. eye_flutter / swallow_proxy  blink bursts; swallow is a proxy only

Honest framing is non-negotiable (docs/science.md): Ekman's
microexpression claims are contested, every category below is a stress /
cognitive-load behaviour that honest nervous people also show, and none
of it is evidence of lying. Every observation carries its caveat, the
cue-load weight for body cues is deliberately low, and the verdict is
always "Truthfulness: Inconclusive".
"""
import math
import re
import statistics

CATEGORIES = {
    "partial_shrug": "Partial shrug",
    "contradictory_head": "Contradictory head movement",
    "face_touch": "Nose / face touching",
    "distancing": "Physical distancing",
    "intense_eye_contact": "Unusual eye contact",
    "eye_flutter": "Eye flutters",
    "swallow_proxy": "Swallowing (proxy)",
}

_EKMAN_CAVEAT = ("Ekman-style 'tells' are contested: this is a stress / "
                 "cognitive-load behaviour that honest, nervous people "
                 "also show. It is not evidence of lying.")


def _obs(type_, start, end, title, detail, metric, meaning, caveat=None):
    return {
        "type": type_, "category": CATEGORIES.get(type_, title),
        "start": round(start, 2), "end": round(end, 2),
        "title": title, "detail": detail, "metric": metric,
        "meaning": meaning, "caveat": caveat or _EKMAN_CAVEAT,
    }


def _lm(frame, name):
    """Landmark [x, y, visibility] or None if missing/low visibility."""
    p = (frame.get("landmarks") or {}).get(name)
    if not p or len(p) < 2:
        return None
    if len(p) > 2 and p[2] is not None and p[2] < 0.5:
        return None
    return p


def _runs(frames, flag, min_dur):
    """Group consecutive flagged frames into runs lasting >= min_dur."""
    runs, run = [], []
    for f in frames:
        if flag(f):
            run.append(f)
        else:
            if run and run[-1]["t"] - run[0]["t"] >= min_dur:
                runs.append(run)
            run = []
    if run and run[-1]["t"] - run[0]["t"] >= min_dur:
        runs.append(run)
    return runs


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


# ---------------------------------------------------------------- shrug
def partial_shrug_observations(pose_track, min_asym=0.035, min_dur=0.4):
    """One shoulder rises (y drops) relative to the other, vs the
    speaker's own baseline asymmetry, sustained >= min_dur."""
    pts = []
    for f in pose_track or []:
        ls, rs = _lm(f, "left_shoulder"), _lm(f, "right_shoulder")
        if ls and rs:
            pts.append((f["t"], ls[1] - rs[1], ls, rs))
    if len(pts) < 8:
        return []
    base = statistics.median([p[1] for p in pts])
    frames = [{"t": t, "asym": a - base} for t, a, _, _ in pts]
    obs = []
    for run in _runs(frames, lambda f: abs(f["asym"]) >= min_asym, min_dur):
        peak = max(run, key=lambda f: abs(f["asym"]))
        side = "left" if peak["asym"] < 0 else "right"
        obs.append(_obs(
            "partial_shrug", run[0]["t"], run[-1]["t"], "Partial shrug",
            f"The {side} shoulder lifted on its own while the other "
            f"stayed put (asymmetry {abs(peak['asym']):.2f} of frame "
            f"height vs this speaker's usual posture).",
            f"one-shoulder lift ({side})",
            "In Ekman's account a one-shoulder shrug can signal "
            "uncertainty or low commitment to what is being said."))
    return obs


# ------------------------------------------------------- head nod/shake
def head_gesture_events(face_track, min_amp=4.0, min_cycles=2,
                        window=2.5):
    """Oscillation in head yaw (shake 'no') / pitch (nod 'yes').

    Returns events [{kind: 'shake'|'nod', start, end, cycles, amp_deg}]
    from zero-crossings around the speaker's median angle. A single
    turn or tilt is not a gesture; it takes >= min_cycles full swings.
    """
    events = []
    for key, kind in (("yaw_deg", "shake"), ("pitch_deg", "nod")):
        pts = [(f["t"], f[key]) for f in face_track or []
               if f.get(key) is not None]
        if len(pts) < 10:
            continue
        base = statistics.median([v for _, v in pts])
        # Significant extrema: direction changes with swing >= min_amp.
        extrema = []
        direction = 0
        extreme = pts[0]
        for t, v in pts[1:]:
            d = v - extreme[1]
            if direction >= 0 and d > 0:
                extreme, direction = (t, v), 1
            elif direction <= 0 and d < 0:
                extreme, direction = (t, v), -1
            elif abs(d) >= min_amp:
                extrema.append(extreme)
                extreme = (t, v)
                direction = 1 if d > 0 else -1
        extrema.append(extreme)
        # Group extrema into gestures: consecutive swings within window,
        # alternating around baseline, amplitude >= min_amp.
        group = []
        def flush(group):
            swings = [abs(group[i + 1][1] - group[i][1])
                      for i in range(len(group) - 1)]
            cycles = len([s for s in swings if s >= min_amp]) / 2.0
            if cycles >= min_cycles:
                events.append({
                    "kind": kind, "start": round(group[0][0], 2),
                    "end": round(group[-1][0], 2),
                    "cycles": round(cycles, 1),
                    "amp_deg": round(max(swings), 1) if swings else 0,
                })
        for e in extrema:
            if group and e[0] - group[-1][0] > window:
                flush(group)
                group = []
            group.append(e)
        if group:
            flush(group)
    events.sort(key=lambda e: e["start"])
    return events


def head_gesture_observations(face_track):
    obs = []
    for e in head_gesture_events(face_track):
        word = "shaking 'no'" if e["kind"] == "shake" else "nodding 'yes'"
        obs.append(_obs(
            "contradictory_head", e["start"], e["end"],
            "Head " + ("shake" if e["kind"] == "shake" else "nod"),
            f"The head is {word} — {e['cycles']:.0f} swings of about "
            f"{e['amp_deg']:.0f}°. The contradiction check below pairs "
            f"this with the words spoken at the same moment.",
            f"{e['kind']} x{e['cycles']:.0f}",
            "Head movements that contradict the words are the classic "
            "'Lie to Me' tell; on their own they mostly mark emphasis "
            "or thinking."))
        obs[-1]["gesture"] = e["kind"]
    return obs


# ------------------------------------------------------------ face touch
_TOUCH_TARGETS = [("nose", "nose"), ("left_ear", "ear"),
                  ("right_ear", "ear"), ("mouth_left", "mouth/neck area"),
                  ("mouth_right", "mouth/neck area")]


def face_touch_observations(pose_track, max_dist=0.09, min_dur=0.3):
    """Wrist close to nose/ear/mouth landmarks, sustained >= min_dur."""
    frames = []
    for f in pose_track or []:
        hit = None
        for wrist_name in ("left_wrist", "right_wrist"):
            w = _lm(f, wrist_name)
            if not w:
                continue
            for lm_name, label in _TOUCH_TARGETS:
                target = _lm(f, lm_name)
                if target and _dist(w, target) <= max_dist:
                    hit = label
                    break
            if hit:
                break
        frames.append({"t": f["t"], "hit": hit})
    obs = []
    for run in _runs(frames, lambda f: f["hit"], min_dur):
        label = run[len(run) // 2]["hit"]
        obs.append(_obs(
            "face_touch", run[0]["t"], run[-1]["t"],
            "Hand to face",
            f"A hand comes up to the {label} and stays there "
            f"{run[-1]['t'] - run[0]['t']:.1f} s.",
            f"touch: {label}",
            "Rubbing the nose, neck or ears is read as self-soothing "
            "under stress in the Ekman tradition."))
    return obs


# ------------------------------------------------------------- distancing
def distancing_observations(pose_track, min_dur=0.8):
    """Lean-back / torso-turn / arms-crossed proxies from pose geometry.

    Lean back: torso scale (shoulder width) shrinks vs baseline.
    Torso turn: shoulder width narrows sharply while hips stay.
    Arms crossed: each wrist crosses the torso midline toward the
    opposite elbow. An object barrier (coffee cup etc.) cannot be
    detected from landmarks and is never claimed.
    """
    frames = []
    for f in pose_track or []:
        ls, rs = _lm(f, "left_shoulder"), _lm(f, "right_shoulder")
        lh, rh = _lm(f, "left_hip"), _lm(f, "right_hip")
        lw, rw = _lm(f, "left_wrist"), _lm(f, "right_wrist")
        le, re_ = _lm(f, "left_elbow"), _lm(f, "right_elbow")
        rec = {"t": f["t"]}
        if ls and rs:
            rec["shoulder_w"] = abs(ls[0] - rs[0])
            rec["mid_x"] = (ls[0] + rs[0]) / 2
        if lh and rh:
            rec["hip_w"] = abs(lh[0] - rh[0])
        if lw and rw and le and re_ and ls and rs:
            mid = (ls[0] + rs[0]) / 2
            # wrists on opposite sides of the midline from their elbows
            rec["crossed"] = ((lw[0] - mid) * (le[0] - mid) < 0 and
                              (rw[0] - mid) * (re_[0] - mid) < 0)
        frames.append(rec)
    obs = []
    widths = [f["shoulder_w"] for f in frames if f.get("shoulder_w")]
    if len(widths) >= 8:
        base_w = statistics.median(widths)
        hips = [f["hip_w"] for f in frames if f.get("hip_w")]
        base_hip = statistics.median(hips) if hips else None

        def lean(f):
            return (f.get("shoulder_w") is not None
                    and f["shoulder_w"] <= base_w * 0.86
                    and (base_hip is None or not f.get("hip_w")
                         or f["hip_w"] <= base_hip * 0.92))
        for run in _runs(frames, lean, min_dur):
            obs.append(_obs(
                "distancing", run[0]["t"], run[-1]["t"], "Leaning back",
                "The torso gets smaller in frame — the speaker leans "
                "back / away from the questioner (shoulder width "
                f"{min(f['shoulder_w'] for f in run) / base_w:.0%} of "
                "their usual).",
                "lean back (proxy)",
                "Physical distancing — leaning back or turning away — "
                "is read as wanting out of the topic. Camera framing "
                "and chair movement produce the same signal."))

        def turn(f):
            return (f.get("shoulder_w") is not None
                    and f["shoulder_w"] <= base_w * 0.72
                    and base_hip and f.get("hip_w")
                    and f["hip_w"] > base_hip * 0.92)
        for run in _runs(frames, turn, min_dur):
            obs.append(_obs(
                "distancing", run[0]["t"], run[-1]["t"], "Torso turn",
                "Shoulders rotate away while the hips stay facing "
                "forward (shoulder width "
                f"{min(f['shoulder_w'] for f in run) / base_w:.0%} of "
                "usual) — a torso-turn proxy.",
                "torso turn (proxy)",
                "Turning the torso away is read as distancing from the "
                "question. Reaching for something looks identical."))
    for run in _runs(frames, lambda f: f.get("crossed"), min_dur):
        obs.append(_obs(
            "distancing", run[0]["t"], run[-1]["t"], "Arms crossed",
            "Both wrists cross the torso midline toward the opposite "
            "elbow — an arms-crossed proxy.",
            "arms crossed (proxy)",
            "Crossed arms are read as a barrier. They also mean cold, "
            "comfortable, or simply a habit."))
    obs.sort(key=lambda o: o["start"])
    return obs


# ------------------------------------------------------- eyes + swallow
def eye_observations(face_track, stare_min=4.0, flutter_count=4,
                     flutter_window=2.0):
    """Intense unblinking eye contact + blink-flutter bursts.

    face_track frames: {t, blink 0..1, gaze_center 0..1 (1 = looking
    straight at camera/interviewer), jaw 0..1, pitch_deg}.
    """
    obs = []
    frames = [f for f in face_track or [] if f.get("blink") is not None]
    if frames:
        def staring(f):
            return (f["blink"] < 0.25
                    and (f.get("gaze_center") is None
                         or f["gaze_center"] >= 0.65))
        for run in _runs(frames, staring, stare_min):
            dur = run[-1]["t"] - run[0]["t"]
            obs.append(_obs(
                "intense_eye_contact", run[0]["t"], run[-1]["t"],
                "Unblinking eye contact",
                f"{dur:.0f} s without a blink, gaze held on the "
                f"interviewer/camera.",
                f"{dur:.0f} s stare",
                "Contrary to the gaze-aversion myth, 'Lie to Me' "
                "points at overly intense, unblinking eye contact — "
                "watching whether the story is believed.",
                "Gaze behaviour has no reliable link to lying in the "
                "research (effect ≈ 0); a stare also marks emphasis, "
                "anger, or a dry-eye contact lens. Shown, weighted "
                "near zero."))
        # blink peaks: rising crossings of 0.6
        peaks, above = [], False
        for f in frames:
            if f["blink"] >= 0.6 and not above:
                peaks.append(f["t"])
                above = True
            elif f["blink"] < 0.4:
                above = False
        i = 0
        while i < len(peaks):
            j = i
            while j + 1 < len(peaks) and \
                    peaks[j + 1] - peaks[i] <= flutter_window:
                j += 1
            if j - i + 1 >= flutter_count:
                obs.append(_obs(
                    "eye_flutter", peaks[i], peaks[j], "Eye flutters",
                    f"{j - i + 1} rapid blinks within "
                    f"{peaks[j] - peaks[i]:.1f} s.",
                    f"{j - i + 1} blinks / {peaks[j] - peaks[i]:.1f} s",
                    "Blink bursts rise with cognitive load and stress "
                    "in the Ekman account."))
                i = j + 1
            else:
                i += 1
    obs.sort(key=lambda o: o["start"])
    return obs


def swallow_proxy_observations(face_track, pose_track=None):
    """Swallow PROXY: jaw closes sharply after being open while the head
    dips — throat movement itself is not visible to landmarks. Labelled
    a proxy everywhere; never presented as a measured swallow."""
    frames = [f for f in face_track or []
              if f.get("jaw") is not None and f.get("pitch_deg") is not None]
    obs = []
    for i in range(1, len(frames)):
        prev, cur = frames[i - 1], frames[i]
        dt = cur["t"] - prev["t"]
        if dt <= 0 or dt > 0.6:
            continue
        jaw_close = prev["jaw"] >= 0.18 and cur["jaw"] <= 0.06
        head_dip = abs(cur["pitch_deg"] - prev["pitch_deg"]) >= 2.5
        if jaw_close and head_dip:
            if obs and cur["t"] - obs[-1]["end"] < 1.5:
                continue  # one proxy event per cluster
            obs.append(_obs(
                "swallow_proxy", prev["t"], cur["t"],
                "Possible swallow (proxy)",
                "The jaw closes sharply with a small head dip — the "
                "landmark pattern a hard swallow can produce. The "
                "throat itself is not measured.",
                "swallow proxy",
                "Hard swallowing is read as throat dryness under "
                "pressure. This is a proxy signal only — finishing a "
                "word looks the same."))
    return obs


def body_observations(pose_track, face_track):
    obs = []
    obs += partial_shrug_observations(pose_track)
    obs += head_gesture_observations(face_track)
    obs += face_touch_observations(pose_track)
    obs += distancing_observations(pose_track)
    obs += eye_observations(face_track)
    obs += swallow_proxy_observations(face_track, pose_track)
    obs.sort(key=lambda o: o["start"])
    return obs


# --------------------------------------------------- contradiction engine
AFFIRMATIVE = {"yes", "yeah", "yep", "yup", "absolutely", "definitely",
               "certainly", "correct", "exactly", "true", "of course",
               "sure", "right"}
DENIAL = {"no", "never", "not", "didn't", "didnt", "don't", "dont",
          "won't", "wont", "none", "nothing", "nope", "isn't", "isnt",
          "wasn't", "wasnt", "haven't", "havent"}
CONFIDENT = {"definitely", "absolutely", "certainly", "completely",
             "totally", "obviously", "clearly", "i swear", "trust me",
             "believe me", "100%", "guaranteed", "no doubt"}


def _norm(word):
    return re.sub(r"[^a-z'%]", "", word.lower())


def _words_near(words, start, end, pad=1.0):
    return [w for w in words
            if w["end"] >= start - pad and w["start"] <= end + pad]


def _phrase_hits(words, phrases):
    """[(start, end, phrase)] for single/multi-word phrase matches."""
    toks = [(_norm(w["word"]), w) for w in words]
    hits = []
    for phrase in phrases:
        parts = phrase.split()
        for i in range(len(toks) - len(parts) + 1):
            if [t for t, _ in toks[i:i + len(parts)]] == parts:
                hits.append((toks[i][1]["start"],
                             toks[i + len(parts) - 1][1]["end"], phrase))
    return hits


def contradiction_observations(words, body_obs, question_end=None):
    """Align body cues with the words: what was said vs what the body did.

    - head shake overlapping affirmative words
    - head nod overlapping denial words
    - partial shrug overlapping a confident claim
    - face touch / distancing starting right after a question
      (question_end marker, or a '?' in the transcript)
    """
    if not words:
        return []
    obs = []
    affirm = _phrase_hits(words, AFFIRMATIVE)
    denial = _phrase_hits(words, DENIAL)
    confident = _phrase_hits(words, CONFIDENT)

    def overlap(a_start, a_end, hits):
        for s, e, phrase in hits:
            if s <= a_end + 1.0 and e >= a_start - 1.0:
                return phrase
        return None

    for o in body_obs:
        if o["type"] == "contradictory_head" and o.get("gesture") == "shake":
            said = overlap(o["start"], o["end"], affirm)
            if said:
                obs.append(_obs(
                    "contradictory_head", o["start"], o["end"],
                    "Says yes, head shakes no",
                    f'Words: "{said}" — while the head shakes "no". '
                    f'The mouth agrees; the head does not.',
                    "words vs head: conflict",
                    "The classic contradiction: a subconscious head "
                    "shake under an affirmative answer."))
        elif o["type"] == "contradictory_head" and o.get("gesture") == "nod":
            said = overlap(o["start"], o["end"], denial)
            if said:
                obs.append(_obs(
                    "contradictory_head", o["start"], o["end"],
                    "Says no, head nods yes",
                    f'Words: "{said}" — while the head nods "yes". '
                    f'The denial and the nod pull opposite ways.',
                    "words vs head: conflict",
                    "Nodding through a denial is read as the body "
                    "agreeing with what the words reject."))
        elif o["type"] == "partial_shrug":
            said = overlap(o["start"], o["end"], confident)
            if said:
                obs.append(_obs(
                    "partial_shrug", o["start"], o["end"],
                    "Confident words, shrugging shoulder",
                    f'Words: "{said}" — a confident claim, while one '
                    f'shoulder lifts in a partial shrug.',
                    "confidence vs shrug",
                    "A one-shoulder shrug under a confident claim is "
                    "read as low commitment to the claim."))
    # face touch / distancing right after a question
    question_marks = [w["end"] for w in words if "?" in w["word"]]
    if question_end is not None:
        question_marks.append(float(question_end))
    for o in body_obs:
        if o["type"] in ("face_touch", "distancing"):
            for q in question_marks:
                if 0 <= o["start"] - q <= 3.0:
                    what = ("hand goes to the face"
                            if o["type"] == "face_touch"
                            else "the body distances itself")
                    obs.append(_obs(
                        o["type"], o["start"], o["end"],
                        "Right after the question: " +
                        ("face touch" if o["type"] == "face_touch"
                         else "distancing"),
                        f"Within {o['start'] - q:.1f} s of the question "
                        f"ending, {what} — before/with the first words "
                        f"of the answer.",
                        "post-question cue",
                        "Cues that fire on the question, before the "
                        "answer is formed, are read as a reaction to "
                        "the topic itself."))
                    break
    obs.sort(key=lambda o: o["start"])
    for o in obs:
        o["contradiction"] = True
    return obs
