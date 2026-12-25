"""Environment check + optional engine/model download (first run).

Core tool runs on the Python standard library + ffmpeg. Optional engines
improve measurement; each is free/open and downloads once:
  faster-whisper (MIT, ~500 MB 'small' model on first transcription)
  librosa (ISC, pYIN pitch)
  mediapipe (Apache-2.0, ~10 MB face_landmarker.task model +
             ~6 MB pose_landmarker_lite.task for body language, v1.2)
Models download HERE, in setup — never inside the app.
"""
import os
import shutil
import subprocess
import sys
import urllib.request

STORE = os.path.expanduser(os.environ.get(
    "TNET_LIES_RADAR_HOME", "~/.tnet-lies-radar"))
FACE_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/"
                  "face_landmarker/face_landmarker/float16/1/"
                  "face_landmarker.task")
POSE_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/"
                  "pose_landmarker/pose_landmarker_lite/float16/1/"
                  "pose_landmarker_lite.task")
MODELS = [("face_landmarker.task", FACE_MODEL_URL, "~10 MB"),
          ("pose_landmarker_lite.task", POSE_MODEL_URL, "~6 MB")]


def check():
    print(f"Python {sys.version.split()[0]}")
    print("ffmpeg:", shutil.which("ffmpeg") or "MISSING - install ffmpeg")
    for mod, label in [("faster_whisper", "faster-whisper (transcription)"),
                       ("librosa", "librosa (pYIN pitch)"),
                       ("mediapipe", "mediapipe (face metrics)")]:
        try:
            __import__(mod)
            print(f"{label}: installed")
        except ImportError:
            print(f"{label}: not installed (optional, graceful fallback)")
    for name, _url, _size in MODELS:
        model = os.path.join(STORE, "models", name)
        print(f"Model {name}:",
              model if os.path.exists(model) else "not downloaded")


def install():
    # av 19 removed an argument faster-whisper 1.2 still passes, which
    # makes every transcription fail.
    pkgs = ["faster-whisper", "av<19", "librosa", "mediapipe"]
    print("Installing optional engines:", ", ".join(pkgs))
    subprocess.run([sys.executable, "-m", "pip", "install", *pkgs],
                   check=False)
    os.makedirs(os.path.join(STORE, "models"), exist_ok=True)
    for name, url, size in MODELS:
        model = os.path.join(STORE, "models", name)
        if not os.path.exists(model):
            print(f"Downloading MediaPipe {name} ({size}, Apache-2.0)...")
            urllib.request.urlretrieve(url, model)
    print("Done. Whisper 'small' (~500 MB) downloads on first transcription.")


if __name__ == "__main__":
    if "--install" in sys.argv:
        install()
    check()
