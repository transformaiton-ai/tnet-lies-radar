# TNet Lies Radar

**v1.2 — body language (Ekman categories) + words-vs-body
contradictions.** Partial shrugs, head shake/nod against the words,
nose/face touching, physical distancing, intense eye contact, eye
flutters and swallowing (proxy) — measured locally, weighted low,
every cue paired with its caveat. Verdict still always Inconclusive.

**v1.1 — the AI analysis now happens inside the tool.** One click on
"Analyze with AI" and Lies Radar runs the Claude Code / Codex / Gemini
CLI already installed on your computer, on your own plan. No copy-paste.

![Upload](assets/01-upload.png)
![Player with overlays](assets/02-player.png)
![Waveform and markers](assets/03-waveform.png)
![Close-up](assets/04-closeup.png)
![Model scorecard](assets/05-scorecard.png)
![Report](assets/06-report.png)
![Demo](assets/demo.gif)
<!-- Feature images/GIF captured from the real studio on a demo
     interview — see assets/README.md. ALO in every picture. -->

**Upload an interview video. ALO measures the face, the voice and the
words — pitch vs baseline, pauses, repetitions, detail richness — and
your own Claude / GPT / Gemini explains every cue. It will not call
anyone a liar, because science says nobody honestly can.**

A Transformaiton.net tool. Runs on your computer, on your own LLM plan.
No API key. The video never leaves your machine — only a compact digest
(transcript + measurements) goes to the model you choose.

## What it does

- **Measures locally** with free/open engines: faster-whisper transcript
  with word timestamps (fillers kept), librosa pYIN pitch vs the
  speaker's own baseline, pauses/quiet intervals, MediaPipe face
  landmarks (brow raises, blink, head tilt/lens angle, mouth).
- **Watches the body (v1.2, Ekman / "Lie to Me" categories)** with
  MediaPipe Pose landmarks: partial shrugs (one shoulder lifts),
  contradictory head movements (shaking "no" while saying "yes",
  nodding through a denial), nose/face touching, physical distancing
  (lean back, torso turn, arms crossed — proxies; an object barrier
  cannot be detected and is never claimed), unusual eye contact
  (long unblinking stare), eye flutters and swallowing (labelled
  proxy). A contradiction engine aligns body cues with the transcript
  — what was said vs what the body did — including cues that fire
  right after the question. Ekman's claims are contested, so body
  cues are weighted low and every observation carries its caveat
  (see docs/science.md). Models download in setup, never in-app.
- **Plays it back like a scope**: face-tracking overlays, right-rail
  observation + "possible meaning" + caveat, waveform with quiet
  intervals and markers, freeze-frame / slow-motion close-ups.
- **Analyzes with AI, inside the tool**: Lies Radar detects the
  Claude Code / Codex / Gemini CLI installed on your computer and runs
  it for you on one click — on your own plan, no API key, nothing to
  copy or paste. Tick two models to compare them side by side. The
  model scores the verbal content (CBCA / Reality Monitoring) with
  quoted evidence and explains what else could cause each cue.
  (Copy-paste remains under "Advanced" as a fallback.)
- **Scores cue load** (Low / Moderate / Elevated) from published effect
  sizes, formula shown in-product. Verdict is always
  **Truthfulness: Inconclusive**. Never a percentage chance of lying.
- **Exports** a one-page HTML/PDF report with disclaimer watermark and
  keeps a local library of past analyses.

Gaze aversion and microexpressions are labelled as popular myths, not
scored. For education and entertainment only — not for hiring,
workplace, school, insurance, legal or relationship decisions.
See [docs/science.md](docs/science.md) and [docs/score.md](docs/score.md).

## Install and run (non-technical)

Tell your Claude Code / Codex / Gemini CLI:

> Install TNet Lies Radar from this repo and open the studio.

Or manually:

```bash
python3 scripts/setup.py            # check your machine
python3 scripts/setup.py --install  # optional engines + face model
```

### Desktop app (recommended)

Lies Radar is a desktop app — it opens in its own window, not in
your browser. One-time setup (needs Node.js 22.12 or newer):

```bash
cd app
npm install     # one-time setup
npm start       # opens the Lies Radar window (first run downloads Electron)
```

The app runs the Python engine hidden behind the window; you never
see a browser or a local address. Python 3.10+ and ffmpeg must be
installed on the machine (the app shows a plain message if Python
is missing).

No Node.js? The studio also runs standalone:
`python3 scripts/serve.py` opens it in your browser instead.

Requirements: Python 3.10+ and ffmpeg. The core runs without the
optional engines (built-in pitch tracker, transcript import); setup
installs faster-whisper, librosa and MediaPipe for full measurement.
First transcription downloads the Whisper model once (~500 MB).

Command line, if you prefer:

```bash
python3 scripts/analyze.py interview.mp4 --question-end 12.5
# in the studio: tick your model(s), press "Analyze with AI" — done.
python3 scripts/digest.py ~/.tnet-lies-radar/analyses/latest/analysis.json --model claude  # advanced fallback only
python3 scripts/report.py ~/.tnet-lies-radar/analyses/latest/analysis.json
```

Analyses live in `~/.tnet-lies-radar/`. No uploads, no face
recognition, no telemetry.

## Tests

```bash
python3 -m unittest discover tests
```

MIT licensed. Built by Transformaiton — transformaiton.net.
