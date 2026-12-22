"""Analyze a video locally: transcript, pitch, pauses, face metrics,
observations, cue load. Engines are optional with graceful fallback:

- faster-whisper (MIT) for word-timestamp transcript; without it, import a
  transcript (--transcript file.srt/.json/.txt) or run scripts/setup.py.
- librosa pYIN (ISC) for pitch; without it, a built-in autocorrelation
  pitch tracker runs (less accurate, clearly labelled).
- MediaPipe Face Landmarker (Apache-2.0) for face metrics; without it,
  face observations are skipped with a plain message.
- MediaPipe Pose Landmarker (Apache-2.0) for body language (v1.2 Ekman
  categories: partial shrug, face touch, distancing, head nod/shake,
  eye contact/flutter, swallow proxy) + words-vs-body contradictions;
  without it, body observations are skipped with a plain message.
  Models download in scripts/setup.py only — never in-app.

Video never leaves the computer. Output: analysis JSON in the store.
"""
import argparse
import json
import math
import os
import struct
import subprocess
import sys
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import body  # noqa: E402
import cues  # noqa: E402

STORE = os.path.expanduser(os.environ.get(
    "TNET_LIES_RADAR_HOME", "~/.tnet-lies-radar"))


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def probe_duration(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "json", path])
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except Exception:
        return 0.0


def extract_wav(video, wav):
    r = run(["ffmpeg", "-y", "-v", "error", "-i", video, "-vn", "-ac", "1",
             "-ar", "16000", wav])
    return r.returncode == 0 and os.path.exists(wav)


def read_wav(path):
    with wave.open(path, "rb") as w:
        rate, n = w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    samples = [s / 32768.0 for s in struct.unpack("<%dh" % (len(raw) // 2), raw)]
    return rate, samples


def peaks_and_quiet(rate, samples, bucket=0.1, quiet_db=-40.0, min_quiet=0.25):
    """Waveform peaks per bucket + quiet intervals below quiet_db dBFS."""
    size = max(1, int(rate * bucket))
    peaks, quiet, run_start = [], [], None
    thresh = 10 ** (quiet_db / 20.0)
    for i in range(0, len(samples), size):
        chunk = samples[i:i + size]
        if not chunk:
            break
        peak = max(abs(s) for s in chunk)
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk))
        peaks.append(round(peak, 4))
        t = i / rate
        if rms < thresh:
            if run_start is None:
                run_start = t
        else:
            if run_start is not None and t - run_start >= min_quiet:
                quiet.append({"start": round(run_start, 2), "end": round(t, 2)})
            run_start = None
    if run_start is not None:
        end = len(samples) / rate
        if end - run_start >= min_quiet:
            quiet.append({"start": round(run_start, 2), "end": round(end, 2)})
    return peaks, quiet


def pitch_autocorr(rate, samples, hop=0.05, fmin=60, fmax=400):
    """Built-in fallback pitch tracker (autocorrelation). Labelled as such."""
    win = int(rate * 0.06)
    step = int(rate * hop)
    min_lag, max_lag = int(rate / fmax), int(rate / fmin)
    track = []
    for start in range(0, max(0, len(samples) - win), step):
        frame = samples[start:start + win]
        rms = math.sqrt(sum(s * s for s in frame) / len(frame))
        if rms < 0.01:
            continue
        best_lag, best_corr = None, 0.0
        energy = sum(s * s for s in frame) or 1e-9
        for lag in range(min_lag, max_lag):
            corr = sum(frame[i] * frame[i + lag]
                       for i in range(0, win - lag, 2)) / energy
            if corr > best_corr:
                best_corr, best_lag = corr, lag
        if best_lag and best_corr > 0.35:
            track.append({"t": round(start / rate, 2),
                          "hz": round(rate / best_lag, 1)})
    return track


def pitch_librosa(wav):
    import librosa  # optional
    y, sr = librosa.load(wav, sr=16000, mono=True)
    f0, voiced, _ = librosa.pyin(y, fmin=60, fmax=400, sr=sr,
                                 hop_length=800)
    track = []
    for i, hz in enumerate(f0):
        if voiced[i] and hz == hz:  # not NaN
            track.append({"t": round(i * 800 / sr, 2), "hz": round(float(hz), 1)})
    return track


def transcribe_whisper(wav, model_size="small"):
    from faster_whisper import WhisperModel  # optional
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, _info = model.transcribe(
        wav, word_timestamps=True, vad_filter=True,
        initial_prompt="Um, uh, er, well, you know, I mean, like...")
    words, text_parts = [], []
    for seg in segments:
        text_parts.append(seg.text.strip())
        for w in seg.words or []:
            words.append({"word": w.word.strip(), "start": round(w.start, 2),
                          "end": round(w.end, 2)})
    return words, " ".join(text_parts)


def import_transcript(path):
    """SRT, JSON [{word,start,end}] / {words:[...]}, or plain text
    (words spread evenly — timings approximate, labelled)."""
    raw = open(path, encoding="utf-8", errors="replace").read()
    if path.lower().endswith(".json"):
        data = json.loads(raw)
        words = data["words"] if isinstance(data, dict) else data
        return ([{"word": w["word"], "start": float(w["start"]),
                  "end": float(w["end"])} for w in words],
                " ".join(w["word"] for w in words), False)
    if "-->" in raw:  # SRT
        words, text_parts = [], []
        for block in raw.replace("\r\n", "\n").split("\n\n"):
            lines = [l for l in block.split("\n") if l.strip()]
            timing = next((l for l in lines if "-->" in l), None)
            if not timing:
                continue
            def ts(s):
                h, m, rest = s.strip().split(":")
                sec, ms = rest.split(",")
                return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000
            start, end = [ts(p) for p in timing.split("-->")]
            text = " ".join(l for l in lines if "-->" not in l
                            and not l.strip().isdigit())
            toks = text.split()
            text_parts.append(text)
            for i, tok in enumerate(toks):
                words.append({"word": tok,
                              "start": round(start + (end - start) * i / max(len(toks), 1), 2),
                              "end": round(start + (end - start) * (i + 1) / max(len(toks), 1), 2)})
        return words, " ".join(text_parts), False
    toks = raw.split()
    words = [{"word": t, "start": round(i * 0.4, 2),
              "end": round(i * 0.4 + 0.35, 2)} for i, t in enumerate(toks)]
    return words, raw.strip(), True


def face_mediapipe(video, model_path, fps=5):
    """MediaPipe Face Landmarker -> [{t, brow, blink, roll_deg, mouth}].
    Raises ImportError/FileNotFoundError when unavailable."""
    import mediapipe as mp  # optional
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision
    if not os.path.exists(model_path):
        raise FileNotFoundError(model_path)
    options = vision.FaceLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=model_path),
        running_mode=vision.RunningMode.VIDEO, num_faces=1,
        output_face_blendshapes=True,
        output_facial_transformation_matrixes=True)
    track = []
    with vision.FaceLandmarker.create_from_options(options) as landmarker:
        cap_cmd = ["ffmpeg", "-v", "error", "-i", video, "-vf",
                   f"fps={fps},scale=640:-1", "-f", "rawvideo",
                   "-pix_fmt", "rgb24", "-"]
        # Frame size unknown without probe; use image2pipe PNG instead.
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            run(["ffmpeg", "-y", "-v", "error", "-i", video, "-vf",
                 f"fps={fps},scale=640:-1", os.path.join(tmp, "f%06d.png")])
            frames = sorted(os.listdir(tmp))
            for idx, name in enumerate(frames):
                img = mp.Image.create_from_file(os.path.join(tmp, name))
                result = landmarker.detect_for_video(
                    img, int(idx * 1000 / fps))
                if not result.face_blendshapes:
                    continue
                shapes = {c.category_name: c.score
                          for c in result.face_blendshapes[0]}
                roll = yaw = pitch = None
                if result.facial_transformation_matrixes:
                    m = result.facial_transformation_matrixes[0]
                    # roll/yaw/pitch from the rotation matrix
                    roll = round(math.degrees(math.atan2(m[1][0], m[0][0])), 1)
                    yaw = round(math.degrees(math.atan2(-m[2][0], m[0][0])), 1)
                    pitch = round(math.degrees(math.atan2(m[2][1], m[2][2])), 1)
                # gaze centredness: 1 = looking straight ahead, from the
                # eyeLook blendshapes (proxy, labelled as such in docs)
                look = max(shapes.get("eyeLookInLeft", 0),
                           shapes.get("eyeLookOutLeft", 0),
                           shapes.get("eyeLookInRight", 0),
                           shapes.get("eyeLookOutRight", 0),
                           shapes.get("eyeLookUpLeft", 0),
                           shapes.get("eyeLookDownLeft", 0),
                           shapes.get("eyeLookUpRight", 0),
                           shapes.get("eyeLookDownRight", 0))
                track.append({
                    "t": round(idx / fps, 2),
                    "brow": round(max(shapes.get("browInnerUp", 0),
                                      shapes.get("browOuterUpLeft", 0),
                                      shapes.get("browOuterUpRight", 0)), 3),
                    "blink": round(max(shapes.get("eyeBlinkLeft", 0),
                                       shapes.get("eyeBlinkRight", 0)), 3),
                    "mouth": round(shapes.get("jawOpen", 0), 3),
                    "jaw": round(shapes.get("jawOpen", 0), 3),
                    "gaze_center": round(max(0.0, 1.0 - look), 3),
                    "roll_deg": roll, "yaw_deg": yaw, "pitch_deg": pitch,
                })
    return track


# MediaPipe Pose landmark indices we keep (33 total; body.py uses these).
POSE_LANDMARKS = {
    0: "nose", 2: "left_eye", 5: "right_eye", 7: "left_ear",
    8: "right_ear", 9: "mouth_left", 10: "mouth_right",
    11: "left_shoulder", 12: "right_shoulder", 13: "left_elbow",
    14: "right_elbow", 15: "left_wrist", 16: "right_wrist",
    23: "left_hip", 24: "right_hip",
}


def pose_mediapipe(video, model_path, fps=5):
    """MediaPipe Pose Landmarker -> [{t, landmarks:{name:[x,y,vis]}}].
    Raises ImportError/FileNotFoundError when unavailable."""
    import mediapipe as mp  # optional
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision
    if not os.path.exists(model_path):
        raise FileNotFoundError(model_path)
    options = vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=model_path),
        running_mode=vision.RunningMode.VIDEO, num_poses=1)
    track = []
    with vision.PoseLandmarker.create_from_options(options) as landmarker:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            run(["ffmpeg", "-y", "-v", "error", "-i", video, "-vf",
                 f"fps={fps},scale=640:-1", os.path.join(tmp, "f%06d.png")])
            frames = sorted(os.listdir(tmp))
            for idx, name in enumerate(frames):
                img = mp.Image.create_from_file(os.path.join(tmp, name))
                result = landmarker.detect_for_video(
                    img, int(idx * 1000 / fps))
                if not result.pose_landmarks:
                    continue
                lm = result.pose_landmarks[0]
                track.append({
                    "t": round(idx / fps, 2),
                    "landmarks": {
                        label: [round(lm[i].x, 3), round(lm[i].y, 3),
                                round(getattr(lm[i], "visibility", 1) or 0, 3)]
                        for i, label in POSE_LANDMARKS.items()
                        if i < len(lm)},
                })
    return track


def analyze(video, transcript_path=None, question_end=None, out_id=None,
            whisper_model="small"):
    os.makedirs(os.path.join(STORE, "analyses"), exist_ok=True)
    notes = []
    duration = probe_duration(video)
    work = os.path.join(STORE, "analyses", out_id or "latest")
    os.makedirs(work, exist_ok=True)
    wav = os.path.join(work, "audio.wav")
    if not extract_wav(video, wav):
        raise SystemExit("Could not read audio from that video. "
                         "Try an MP4/MOV/WebM with sound.")
    rate, samples = read_wav(wav)
    if not duration:
        duration = len(samples) / rate
    peaks, quiet = peaks_and_quiet(rate, samples)

    # Transcript
    words, transcript, approx = [], "", False
    if transcript_path:
        words, transcript, approx = import_transcript(transcript_path)
        notes.append("Transcript imported from file"
                     + (" (word timings approximate)." if approx else "."))
    else:
        try:
            words, transcript = transcribe_whisper(wav, whisper_model)
            notes.append(f"Transcript by faster-whisper ({whisper_model}), "
                         "fillers preserved.")
        except ImportError:
            notes.append("No transcription engine installed and no transcript "
                         "given: word cues skipped. Run scripts/setup.py to "
                         "install faster-whisper, or pass --transcript.")
        except Exception as exc:  # model download failure etc.
            notes.append(f"Transcription failed ({exc}); word cues skipped.")

    # Pitch
    try:
        pitch_track = pitch_librosa(wav)
        pitch_engine = "librosa pYIN"
    except ImportError:
        pitch_track = pitch_autocorr(rate, samples)
        pitch_engine = "built-in autocorrelation (install librosa for pYIN)"
        notes.append("Pitch measured with the built-in tracker; install "
                     "librosa via scripts/setup.py for pYIN accuracy.")
    pitch = cues.pitch_stats(pitch_track)

    # Face
    face_track = []
    model_path = os.path.join(STORE, "models", "face_landmarker.task")
    try:
        face_track = face_mediapipe(video, model_path)
        notes.append("Face measured with MediaPipe Face Landmarker "
                     "(landmarks only, no identification).")
    except ImportError:
        notes.append("MediaPipe not installed: face observations skipped. "
                     "Run scripts/setup.py to enable them.")
    except FileNotFoundError:
        notes.append("MediaPipe model file missing: face observations "
                     "skipped. Run scripts/setup.py to download it "
                     "(~10 MB, Apache-2.0).")
    except Exception as exc:
        notes.append(f"Face analysis failed ({exc}); skipped.")

    # Body (v1.2 Ekman categories; pose model from setup, never in-app)
    pose_track = []
    pose_model = os.path.join(STORE, "models", "pose_landmarker_lite.task")
    try:
        pose_track = pose_mediapipe(video, pose_model)
        notes.append("Body measured with MediaPipe Pose Landmarker "
                     "(landmarks only, no identification). Body cues "
                     "are weighted low — see docs/science.md.")
    except ImportError:
        notes.append("MediaPipe not installed: body-language "
                     "observations skipped. Run scripts/setup.py "
                     "--install to enable them.")
    except FileNotFoundError:
        notes.append("MediaPipe pose model missing: body-language "
                     "observations skipped. Run scripts/setup.py "
                     "--install to download it in setup (never in-app).")
    except Exception as exc:
        notes.append(f"Body analysis failed ({exc}); skipped.")

    observations = []
    observations += cues.transcript_observations(words)
    observations += cues.pause_observations(quiet)
    if pitch:
        observations += cues.pitch_observations(pitch_track,
                                                pitch["baseline_hz"])
    observations += cues.face_observations(face_track)
    body_obs = body.body_observations(pose_track, face_track)
    observations += body_obs
    observations += body.contradiction_observations(
        words, body_obs, question_end=question_end)
    observations.sort(key=lambda o: o["start"])
    for i, o in enumerate(observations, 1):
        o["id"] = i

    latency = None
    if question_end is not None and words:
        after = [w for w in words if w["start"] >= question_end]
        if after:
            latency = round(after[0]["start"] - question_end, 2)

    metrics = cues.speech_metrics(words, duration) if words else None
    components = cues.measured_components(observations, metrics, pitch,
                                          duration)
    if latency is not None:
        components["latency"] = min(1.0, max(0.0, (latency - 0.5) / 2.5))
    label, score, breakdown = cues.cue_load(components)

    analysis = {
        "id": out_id or "latest",
        "video": os.path.abspath(video),
        "duration": round(duration, 2),
        "verdict": cues.VERDICT,
        "disclaimer": cues.DISCLAIMER,
        "short_disclaimer": cues.SHORT_DISCLAIMER,
        "cue_load": {"label": label, "score": score, "breakdown": breakdown,
                     "components": components},
        "transcript": transcript,
        "words": words,
        "metrics": metrics,
        "pitch": pitch,
        "pitch_engine": pitch_engine,
        "pitch_track": pitch_track,
        "peaks": peaks,
        "peak_bucket_seconds": 0.1,
        "quiet_intervals": quiet,
        "face_track": face_track,
        "pose_track": pose_track,
        "body_categories": body.CATEGORIES,
        "observations": observations,
        "response_latency_seconds": latency,
        "myths": cues.MYTHS,
        "notes": notes,
        "scorecard": None,
    }
    out = os.path.join(work, "analysis.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(analysis, f, indent=1)
    return analysis, out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("video")
    ap.add_argument("--transcript", help="SRT/JSON/text transcript file")
    ap.add_argument("--question-end", type=float,
                    help="second where the question ends (response latency)")
    ap.add_argument("--id", help="analysis id (folder name in the store)")
    ap.add_argument("--whisper-model", default="small")
    args = ap.parse_args()
    analysis, out = analyze(args.video, args.transcript, args.question_end,
                            args.id, args.whisper_model)
    print(json.dumps({
        "analysis_file": out,
        "verdict": analysis["verdict"],
        "cue_load": analysis["cue_load"]["label"],
        "observations": len(analysis["observations"]),
        "notes": analysis["notes"],
    }, indent=1))
