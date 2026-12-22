"""Build the model digest prompt, and import/merge the model's reply.

Since v1.1 the normal path is model_runner.py: the tool itself spawns the
customer's Claude Code / Codex / Gemini CLI headless, inside the tool, on
their own plan — no API key, no copy-paste. This module builds the digest
(transcript + measurements + observations + CBCA/RM rubric) and parses the
JSON reply (stripping any "% chance of lying"). The CLI below keeps the
copy-paste flow as an advanced fallback.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cues  # noqa: E402

MODELS = {
    "claude": "Claude Code (your plan)",
    "gpt": "Codex / GPT (your plan)",
    "gemini": "Gemini CLI (your plan)",
}

RUBRIC = """Score the verbal content with the CBCA / Reality-Monitoring rubric.
For each criterion give 0 (absent), 1 (present) or 2 (strongly present),
with a short quoted evidence snippet from the transcript:
logical_structure, quantity_of_details, contextual_embedding,
interactions, reproduction_of_conversation, unexpected_complications,
unusual_details, superfluous_details, accurately_reported_details_misunderstood,
related_external_associations, accounts_of_subjective_mental_state,
attribution_of_perpetrator_mental_state, spontaneous_corrections,
admitting_lack_of_memory, raising_doubts_about_own_testimony,
self_deprecation, pardoning_the_other_person, details_characteristic_of_offence,
sensory_details, spatial_details, temporal_details, affective_details,
cognitive_operations.
Also rate these verbal cue components from 0.0 to 1.0 (higher = more
deception-associated in the literature, NOT a probability of lying):
immediacy (1 = indirect/evasive), ambivalence, uncertainty, detail
(1 = very few details for the length)."""


def build_digest(analysis):
    lines = [
        "LIES RADAR DIGEST",
        f"Verdict (fixed, do not change): {cues.VERDICT}",
        f"Duration: {analysis['duration']} s",
        f"Cue load (measured locally): {analysis['cue_load']['label']}",
        "",
        "RULES FOR THE MODEL",
        "- You are interpreting measurements, not detecting lies. Never "
        "output a percentage or probability of lying; it will be stripped.",
        "- For every observation, say what else could explain it.",
        "- Body-language observations (Ekman categories, words-vs-body "
        "contradictions) are contested stress cues, weighted low. "
        "Never present them as evidence of lying.",
        "- End your summary with the inconclusive framing.",
        "",
        "TRANSCRIPT (word timings in the JSON below)",
        analysis.get("transcript") or "(no transcript)",
        "",
        "METRICS",
        json.dumps({"speech": analysis.get("metrics"),
                    "pitch": analysis.get("pitch"),
                    "response_latency_seconds":
                        analysis.get("response_latency_seconds")}, indent=1),
        "",
        "OBSERVATIONS (measured locally, deterministic)",
    ]
    for o in analysis["observations"]:
        lines.append(f"[{o['start']:.1f}s] {o['title']}: {o['detail']} "
                     f"Caveat: {o['caveat']}")
    lines += ["", "YOUR TASK", RUBRIC, "",
              "Reply with ONLY a JSON object in this shape:",
              json.dumps({
                  "model": "<your name>",
                  "cbca": {"logical_structure": {"score": 0,
                                                 "evidence": "quote"}},
                  "verbal_components": {"immediacy": 0.0, "ambivalence": 0.0,
                                        "uncertainty": 0.0, "detail": 0.0},
                  "observation_commentary": [
                      {"start": 0.0, "commentary": "what else could "
                                                   "explain this"}],
                  "summary": "ends with the inconclusive framing",
              }, indent=1)]
    return "\n".join(lines)


def import_reply(analysis, reply_text, model_key):
    """Parse the model's JSON reply, strip lie-%, merge verbal components
    into the cue load, return updated analysis."""
    match = re.search(r"\{.*\}", reply_text, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in the model reply.")
    data = json.loads(match.group(0))
    summary, note = cues.strip_lie_percentages(data.get("summary", ""))
    if note:
        summary = (summary + "\n" + note).strip()
    if cues.VERDICT.lower() not in summary.lower():
        summary = (summary + "\n" + cues.VERDICT + ". " +
                   cues.SHORT_DISCLAIMER).strip()
    card = {
        "model": model_key,
        "model_label": MODELS.get(model_key, model_key),
        "cbca": data.get("cbca", {}),
        "verbal_components": data.get("verbal_components", {}),
        "observation_commentary": data.get("observation_commentary", []),
        "summary": summary,
    }
    cards = analysis.get("scorecards") or []
    cards = [c for c in cards if c["model"] != model_key] + [card]
    analysis["scorecards"] = cards
    analysis["scorecard"] = card
    # Recompute cue load with verbal components merged (measured ones win
    # where both exist, e.g. uncertainty from hedge words).
    components = dict(analysis["cue_load"].get("components", {}))
    for k, v in card["verbal_components"].items():
        if k in cues.WEIGHTS and isinstance(v, (int, float)):
            components.setdefault(k, float(v)) if k == "uncertainty" \
                else components.update({k: float(v)})
    label, score, breakdown = cues.cue_load(components)
    analysis["cue_load"] = {"label": label, "score": score,
                            "breakdown": breakdown, "components": components}
    return analysis


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("analysis_json")
    ap.add_argument("--model", choices=list(MODELS), default="claude")
    ap.add_argument("--compare", choices=list(MODELS),
                    help="also build a digest for a second model")
    ap.add_argument("--import", dest="import_file",
                    help="file containing the model's JSON reply")
    args = ap.parse_args()
    analysis = json.load(open(args.analysis_json, encoding="utf-8"))
    if args.import_file:
        reply = open(args.import_file, encoding="utf-8").read()
        analysis = import_reply(analysis, reply, args.model)
        json.dump(analysis, open(args.analysis_json, "w", encoding="utf-8"),
                  indent=1)
        print(json.dumps({"imported": args.model,
                          "cue_load": analysis["cue_load"]["label"],
                          "verdict": analysis["verdict"]}, indent=1))
    else:
        digest = build_digest(analysis)
        base = os.path.dirname(os.path.abspath(args.analysis_json))
        for key in [args.model] + ([args.compare] if args.compare else []):
            path = os.path.join(base, f"digest-{key}.md")
            header = (f"Paste this whole file into {MODELS[key]}, or point "
                      f"your LLM at it. It contains the transcript and "
                      f"measurements only \u2014 the video itself stays on "
                      f"your computer.\n\n---\n\n")
            open(path, "w", encoding="utf-8").write(header + digest)
            print(path)
