# TNet Lies Radar

![Upload](assets/01-upload.png)
![Player with overlays](assets/02-player.png)
![Waveform and markers](assets/03-waveform.png)
![Close-up](assets/04-closeup.png)
![Model scorecard](assets/05-scorecard.png)
![Report](assets/06-report.png)
![Demo](assets/demo.gif)
<!-- Feature images/GIF: capture from the real studio before the page is
     final — see assets/README.md. ALO in every picture. -->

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
- **Plays it back like a scope**: face-tracking overlays, right-rail
  observation + "possible meaning" + caveat, waveform with quiet
  intervals and markers, freeze-frame / slow-motion close-ups.
- **Asks your model**: pick Claude, GPT or Gemini — or compare two.
  The model scores the verbal content (CBCA / Reality Monitoring) with
  quoted evidence and explains what else could cause each cue.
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
your browser. One-time setup (needs Node.js):

```bash
cd app
npm install     # fetches Electron once
npm start       # opens the Lies Radar window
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
python3 scripts/digest.py ~/.tnet-lies-radar/analyses/latest/analysis.json --model claude --compare gpt
python3 scripts/report.py ~/.tnet-lies-radar/analyses/latest/analysis.json
```

Analyses live in `~/.tnet-lies-radar/`. No uploads, no face
recognition, no telemetry.

## Tests

```bash
python3 -m unittest discover tests
```

MIT licensed. Built by Transformaiton — transformaiton.net.
