# Demo clip

No demo video ships in v1 (rights + likeness are Royal's call).
Best demo: Royal on camera answering one hard question for ~45 seconds,
or a public-domain interview. Drop the file in the studio, or run:

    python3 scripts/analyze.py examples/demo-clip.mp4

`demo-transcript.json` is a synthetic word-timestamp transcript you can
pair with any clip to see repetition/pause observations immediately:

    python3 scripts/analyze.py your-clip.mp4 --transcript examples/demo-transcript.json
