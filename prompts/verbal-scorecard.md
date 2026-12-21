# Verbal scorecard prompt (CBCA / Reality Monitoring)

Used by scripts/digest.py — the digest already contains this rubric.
The chosen model (Claude / GPT / Gemini, customer's plan) scores each
criterion 0/1/2 with quoted evidence, rates immediacy / ambivalence /
uncertainty / detail 0.0–1.0, and must never output a probability of
lying. Any such sentence is stripped on import.
