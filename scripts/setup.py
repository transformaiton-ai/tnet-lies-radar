"""Environment check + optional engine/model download (first run).

Core tool runs on the Python standard library + ffmpeg. Optional engines
improve measurement; each is free/open and downloads once:
  faster-whisper (MIT, ~500 MB 'small' model on first transcription)
  librosa (ISC, pYIN pitch)
  mediapipe (Apache-2.0, ~10 MB face_landmarker.task model)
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
    model = os.path.join(STORE, "models", "face_landmarker.task")
    print("Face model:", model if os.path.exists(model) else "not downloaded")


def install():
    pkgs = ["faster-whisper", "librosa", "mediapipe"]
    print("Installing optional engines:", ", ".join(pkgs))
    subprocess.run([sys.executable, "-m", "pip", "install", *pkgs],
                   check=False)
    model = os.path.join(STORE, "models", "face_landmarker.task")
    os.makedirs(os.path.dirname(model), exist_ok=True)
    if not os.path.exists(model):
        print("Downloading MediaPipe face model (~10 MB, Apache-2.0)...")
        urllib.request.urlretrieve(FACE_MODEL_URL, model)
    print("Done. Whisper 'small' (~500 MB) downloads on first transcription.")


if __name__ == "__main__":
    if "--install" in sys.argv:
        install()
    check()
