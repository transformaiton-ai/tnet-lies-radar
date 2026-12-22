"""Lies Radar core: cue detection + cue-load scoring.

Deterministic measurement layer. Same input -> same observations and same
score, regardless of which LLM later interprets them. Standard library only.

Science framing (see docs/science.md): cues are weak (DePaulo et al. 2003,
effect sizes d ~ 0.2-0.3). This module NEVER outputs a probability of
lying. The verdict is always "Truthfulness: Inconclusive".
"""
import re
import statistics

VERDICT = "Truthfulness: Inconclusive"
SHORT_DISCLAIMER = "These cues cannot tell us if they lied."
DISCLAIMER = (
    "Lies Radar measures behaviour; it does not detect lies. Decades of "
    "research show that people \u2014 and machines \u2014 cannot reliably tell truth "
    "from deception by watching a face or listening to a voice (human "
    "accuracy \u2248 54%, barely above chance). Raised eyebrows, pitch changes, "
    "pauses and repeated words also happen when honest people are nervous, "
    "thinking hard, or afraid of not being believed. Treat every "
    "observation here as a question to explore, never as evidence about a "
    "person. For education and entertainment only. Do not use for hiring, "
    "workplace, school, insurance, legal or relationship decisions."
)

# Published effect sizes (DePaulo et al. 2003 meta-analysis; latency from
# Sporer & Schwandt). These are the cue-load weights, shown in-product.
WEIGHTS = {
    "immediacy": 0.55,      # verbal scorecard (model-scored)
    "ambivalence": 0.34,    # verbal scorecard
    "uncertainty": 0.30,    # verbal scorecard + hedge words
    "detail": 0.30,         # verbal scorecard (fewer details -> load)
    "vocal_tension": 0.26,  # pitch variability proxy
    "repetition": 0.21,     # measured: repeated words/phrases, restarts
    "pitch": 0.21,          # measured: pitch excursions vs baseline
    "latency": 0.18,        # measured: response latency / long pauses
    # Body language (v1.2, Ekman categories): deliberately LOW weight.
    # No meta-analysis supports these as deception cues at DePaulo
    # levels; 0.10 is a ceiling, not an effect size (docs/science.md).
    "body_language": 0.10,  # measured: shrug/touch/distancing/eyes...
    "contradiction": 0.12,  # measured: words vs body conflicts
}

MYTHS = {
    "gaze": "Popular myth \u2014 research finds no reliable link between gaze "
            "aversion and lying (effect \u2248 0). Not scored.",
    "microexpression": "Popular myth \u2014 microexpressions are rare (~2% of "
                       "expressions) and do not distinguish truth from lies. "
                       "Not scored.",
}

FILLERS = {"um", "uh", "erm", "er", "ah", "hmm", "like", "you know"}
HEDGES = {"maybe", "perhaps", "probably", "possibly", "sort of", "kind of",
          "i guess", "i think", "i suppose", "might", "could be",
          "not sure", "i don't remember", "i dont remember", "honestly",
          "to be honest", "believe me", "trust me"}


def _norm(word):
    return re.sub(r"[^a-z']", "", word.lower())


def transcript_observations(words):
    """words: [{word, start, end}] -> observation dicts.

    Detects repeated words/phrases, restarts, filled pauses, hedge clusters.
    """
    obs = []
    toks = [(_norm(w["word"]), w) for w in words if _norm(w["word"])]
    i = 0
    while i < len(toks):
        # repeated word run: "you could, you could, you could" / "that, that"
        # single-word repetition
        j = i
        while j + 1 < len(toks) and toks[j + 1][0] == toks[i][0]:
            j += 1
        if j > i and toks[i][0] not in ("a", "the"):
            obs.append({
                "type": "repetition", "start": toks[i][1]["start"],
                "end": toks[j][1]["end"],
                "title": "Repeated words",
                "detail": f'"{toks[i][0]}" repeated {j - i + 1}x in a row.',
                "metric": f"{j - i + 1}x \"{toks[i][0]}\"",
                "meaning": "Repetition can buy time to put the next thought "
                           "into words.",
                "caveat": "It also happens when anyone searches for a word, "
                          "tells a complex story, or is interrupted.",
            })
            i = j + 1
            continue
        # two-word phrase repetition
        if i + 3 < len(toks) and toks[i][0] == toks[i + 2][0] \
                and toks[i + 1][0] == toks[i + 3][0]:
            phrase = f"{toks[i][0]} {toks[i+1][0]}"
            count, k = 2, i + 4
            while k + 1 < len(toks) and toks[k][0] == toks[i][0] \
                    and toks[k + 1][0] == toks[i + 1][0]:
                count += 1
                k += 2
            obs.append({
                "type": "repetition", "start": toks[i][1]["start"],
                "end": toks[k - 1][1]["end"],
                "title": "Repeated phrase",
                "detail": f'"{phrase}" repeated {count}x before continuing.',
                "metric": f"{count}x \"{phrase}\"",
                "meaning": "Repeating a phrase can buy time to formulate "
                           "what comes next.",
                "caveat": "Common in spontaneous speech, emphasis, and "
                          "when a speaker restarts a sentence.",
            })
            i = k
            continue
        i += 1
    # filled pauses + restarts (filler followed by repeated start)
    for idx, (tok, w) in enumerate(toks):
        if tok in ("um", "uh", "erm", "er"):
            obs.append({
                "type": "filled_pause", "start": w["start"], "end": w["end"],
                "title": "Filled pause",
                "detail": f'"{tok}" \u2014 a hesitation sound.',
                "metric": tok,
                "meaning": "Hesitation rises when a question is hard or the "
                           "answer is being constructed on the spot.",
                "caveat": "Fillers are normal speech; their rate varies by "
                          "person, language and habit.",
            })
    obs.sort(key=lambda o: o["start"])
    return obs


def pause_observations(quiet_intervals, min_long=1.2):
    """quiet_intervals: [{start,end}] below threshold >= 0.25s."""
    obs = []
    for q in quiet_intervals:
        dur = q["end"] - q["start"]
        if dur >= min_long:
            obs.append({
                "type": "long_pause", "start": q["start"], "end": q["end"],
                "title": "Long pause",
                "detail": f"{dur:.1f} s of silence mid-answer.",
                "metric": f"{dur:.1f} s pause",
                "meaning": "Longer pauses can mark thinking, recall effort, "
                           "or choosing words carefully.",
                "caveat": "Pauses also mark emotion, emphasis, or simply "
                          "remembering something accurately.",
            })
    return obs


def pitch_stats(pitch_track):
    """pitch_track: [{t, hz}] voiced frames only. Returns baseline etc."""
    vals = [p["hz"] for p in pitch_track if p.get("hz")]
    if len(vals) < 10:
        return None
    return {
        "baseline_hz": round(statistics.median(vals), 1),
        "mean_hz": round(statistics.mean(vals), 1),
        "stdev_hz": round(statistics.pstdev(vals), 1),
        "min_hz": round(min(vals), 1), "max_hz": round(max(vals), 1),
        "frames": len(vals),
    }


def pitch_observations(pitch_track, baseline_hz, threshold_pct=25.0,
                       min_dur=0.3):
    """Excursions >= threshold_pct above baseline sustained >= min_dur."""
    obs, run = [], []
    def flush(run):
        if run and run[-1]["t"] - run[0]["t"] >= min_dur:
            peak = max(run, key=lambda p: p["hz"])
            pct = (peak["hz"] / baseline_hz - 1) * 100
            obs.append({
                "type": "pitch_jump", "start": run[0]["t"], "end": run[-1]["t"],
                "title": "Pitch jump",
                "detail": f"Voice pitch peaked at {peak['hz']:.0f} Hz, "
                          f"{pct:+.0f}% vs the speaker's {baseline_hz:.0f} Hz "
                          f"baseline.",
                "metric": f"{peak['hz']:.0f} Hz ({pct:+.0f}%)",
                "meaning": "Pitch tends to rise with tension and cognitive "
                           "load; it is one of the few cues with research "
                           "support (d \u2248 0.21, higher when stakes are high).",
                "caveat": "Pitch also rises with emphasis, excitement, "
                          "questions, and fear of not being believed.",
            })
    for p in pitch_track:
        if p.get("hz") and p["hz"] >= baseline_hz * (1 + threshold_pct / 100):
            run.append(p)
        else:
            flush(run)
            run = []
    flush(run)
    return obs


def face_observations(face_track):
    """face_track: [{t, brow, blink, roll_deg, mouth}] blendshape-ish 0..1.
    Brow raises and head turns; gaze/microexpression labelled myth only."""
    obs = []
    if not face_track:
        return obs
    brows = [f["brow"] for f in face_track if f.get("brow") is not None]
    if brows:
        base = statistics.median(brows)
        run = []
        def flush_brow(run):
            if run and run[-1]["t"] - run[0]["t"] >= 0.4:
                obs.append({
                    "type": "brow_raise", "start": run[0]["t"],
                    "end": run[-1]["t"], "title": "Raised eyebrows",
                    "detail": "Brows raised well above this speaker's "
                              "resting level.",
                    "metric": "brow raise",
                    "meaning": "Raised brows can add emphasis or mark "
                               "surprise/effort at the start of an answer.",
                    "caveat": "Brow raises are mostly emphasis and "
                              "expression \u2014 weak evidence about anything "
                              "else.",
                })
        for f in face_track:
            if f.get("brow") is not None and f["brow"] > base + 0.25:
                run.append(f)
            else:
                flush_brow(run)
                run = []
        flush_brow(run)
    rolls = [(f["t"], f["roll_deg"]) for f in face_track
             if f.get("roll_deg") is not None]
    if rolls:
        base_roll = statistics.median([r for _, r in rolls])
        run = []
        def flush_roll(run):
            if run and run[-1][0] - run[0][0] >= 0.5:
                peak = max(run, key=lambda x: abs(x[1] - base_roll))
                obs.append({
                    "type": "head_turn", "start": run[0][0], "end": run[-1][0],
                    "title": "Head tilt / turn",
                    "detail": f"Head tilted {peak[1] - base_roll:+.0f}\u00b0 "
                              f"from its usual angle.",
                    "metric": f"{peak[1]:+.0f}\u00b0 lens tilt",
                    "meaning": "Head movement often accompanies emphasis "
                               "or thinking.",
                    "caveat": "No reliable link to deception on its own; "
                              "shown for context, weighted zero.",
                })
        for t, r in rolls:
            if abs(r - base_roll) >= 8:
                run.append((t, r))
            else:
                flush_roll(run)
                run = []
        flush_roll(run)
    obs.sort(key=lambda o: o["start"])
    return obs


def speech_metrics(words, duration):
    toks = [_norm(w["word"]) for w in words if _norm(w["word"])]
    text = " ".join(toks)
    hedges = sum(text.count(h) for h in HEDGES)
    fillers = sum(1 for t in toks if t in ("um", "uh", "erm", "er"))
    minutes = max(duration, 1) / 60.0
    return {
        "words": len(toks),
        "words_per_minute": round(len(toks) / minutes) if duration else 0,
        "fillers": fillers,
        "fillers_per_minute": round(fillers / minutes, 1),
        "hedge_phrases": hedges,
        "unique_word_ratio": round(len(set(toks)) / len(toks), 3) if toks else 0,
    }


def cue_load(components):
    """components: {name: 0..1 deviation} using WEIGHTS keys.
    Returns (label, score_0_1, breakdown). Missing components are skipped
    and weights renormalised; the breakdown says which were used."""
    used = {k: max(0.0, min(1.0, float(v))) for k, v in components.items()
            if k in WEIGHTS and v is not None}
    if not used:
        return ("Low", 0.0, {"used": {}, "note": "No measurable components."})
    total_w = sum(WEIGHTS[k] for k in used)
    score = sum(WEIGHTS[k] * v for k, v in used.items()) / total_w
    label = "Low" if score < 0.33 else "Moderate" if score < 0.66 else "Elevated"
    return (label, round(score, 3), {
        "used": {k: {"deviation": round(v, 3), "weight": WEIGHTS[k]}
                 for k, v in sorted(used.items())},
        "verdict": VERDICT,
        "note": "Cue load describes measurable speech behaviour under load, "
                "weighted by published effect sizes. It is not a measure "
                "of honesty and not a probability of lying.",
    })


def measured_components(observations, metrics, pitch, duration):
    """Map deterministic measurements to 0..1 deviations (documented in
    docs/score.md). Verbal components come from the model scorecard."""
    minutes = max(duration, 1) / 60.0
    reps = sum(1 for o in observations if o["type"] == "repetition")
    pauses = sum(1 for o in observations if o["type"] == "long_pause")
    jumps = sum(1 for o in observations if o["type"] == "pitch_jump")
    comp = {
        # ~4 repetitions/min saturates; typical spontaneous speech ~1/min
        "repetition": min(1.0, (reps / minutes) / 4.0),
        "latency": min(1.0, (pauses / minutes) / 3.0),
    }
    if pitch:
        comp["pitch"] = min(1.0, (jumps / minutes) / 3.0)
        # vocal tension proxy: pitch variability relative to baseline
        cv = pitch["stdev_hz"] / pitch["baseline_hz"] if pitch["baseline_hz"] else 0
        comp["vocal_tension"] = min(1.0, max(0.0, (cv - 0.12) / 0.25))
    if metrics:
        comp["uncertainty"] = min(1.0, metrics["hedge_phrases"] / max(minutes, 0.1) / 6.0)
    # Body language (v1.2): only scored when body tracking actually ran
    # (observations carry a category); ~6 body cues/min saturates.
    body_types = {"partial_shrug", "contradictory_head", "face_touch",
                  "distancing", "intense_eye_contact", "eye_flutter",
                  "swallow_proxy"}
    body = [o for o in observations if o["type"] in body_types
            and not o.get("contradiction")]
    contradictions = [o for o in observations if o.get("contradiction")]
    if body or contradictions:
        comp["body_language"] = min(1.0, (len(body) / minutes) / 6.0)
        comp["contradiction"] = min(1.0, (len(contradictions) / minutes) / 3.0)
    return comp


_LIE_PCT = re.compile(
    r"[^.\n]*\b\d{1,3}\s*(?:%|percent)\s*(?:chance|probability|likely|"
    r"likelihood)?[^.\n]*\b(?:lying|lie|deceptive|deception|truthful)\b[^.\n]*\.?",
    re.IGNORECASE)
_LIE_PCT2 = re.compile(
    r"[^.\n]*\b(?:chance|probability|likelihood)\s+of\s+(?:lying|deception)"
    r"[^.\n]*\.?", re.IGNORECASE)


def strip_lie_percentages(text):
    """Remove any model sentence claiming a % chance of lying (spec rule)."""
    cleaned, removed = _LIE_PCT.subn("", text or "")
    cleaned, removed2 = _LIE_PCT2.subn("", cleaned)
    note = ""
    if removed or removed2:
        note = ("[Lies Radar removed a percentage claim about lying: "
                "no such number is scientifically defensible. " + VERDICT + "]")
    return cleaned.strip(), note
