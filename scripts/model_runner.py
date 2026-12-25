"""Run the AI model analysis INSIDE Lies Radar (v1.1).

The tool detects the customer's own AI CLIs — Claude Code (`claude`),
Codex (`codex`), Gemini CLI (`gemini`) — and, on one click, spawns the
chosen one headless with the digest prompt (transcript + measurements +
observations + CBCA/RM rubric). The reply is parsed, any "% chance of
lying" is stripped, verbal components merge into the cue load, and the
scorecard shows in the studio. Everything runs on the customer's own
plan tokens. No API key, no copy-paste (that stays as an advanced
fallback in digest.py / the studio).
"""
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import digest as digester  # noqa: E402

VERSION = "1.2"
DEFAULT_TIMEOUT = 300  # seconds; models can be slow on a long transcript

CLIS = {
    "claude": {
        "label": "Claude Code",
        "exe": "claude",
        "install_hint": "Install Claude Code (claude.com/code) and sign in "
                        "with your Claude plan, then press Refresh.",
    },
    "gpt": {
        "label": "Codex (GPT)",
        "exe": "codex",
        "install_hint": "Install Codex (openai.com/codex) and sign in with "
                        "your ChatGPT plan, then press Refresh.",
    },
    "gemini": {
        "label": "Gemini CLI",
        "exe": "gemini",
        "install_hint": "Install Gemini CLI (geminicli.com) and sign in "
                        "with your Google account, then press Refresh.",
    },
}

STRICT_RETRY = (
    "\n\nIMPORTANT: your previous reply could not be parsed. Reply with "
    "ONLY the JSON object described above — no markdown fences, no "
    "commentary before or after, no percentage or probability of lying."
)

_LOGIN_HINTS = ("login", "log in", "sign in", "signin", "auth",
                "unauthorized", "not authenticated", "api key",
                "credentials", "oauth")


class ModelError(Exception):
    """Plain-language failure the studio can show as-is."""

    def __init__(self, message, raw_reply=None):
        super().__init__(message)
        self.raw_reply = raw_reply


def detect(which=shutil.which):
    """Which model CLIs are installed on this computer?"""
    found = []
    for key, spec in CLIS.items():
        path = which(spec["exe"])
        found.append({
            "key": key,
            "label": spec["label"],
            "exe": spec["exe"],
            "installed": bool(path),
            "path": path,
            "install_hint": None if path else spec["install_hint"],
        })
    return found


def build_command(model_key, exe_path):
    """Headless invocation; the digest prompt goes on stdin so long
    transcripts never hit command-line length limits."""
    if model_key == "claude":
        return [exe_path, "-p"]
    if model_key == "gpt":  # Codex: `exec -` reads the prompt from stdin
        return [exe_path, "exec", "--skip-git-repo-check", "-"]
    if model_key == "gemini":  # -p triggers headless; stdin is appended
        return [exe_path, "-p",
                "Follow the Lies Radar digest instructions provided on "
                "standard input exactly."]
    raise ModelError(f"Unknown model: {model_key}")


def _spawn(model_key, exe_path, prompt, timeout, runner):
    try:
        # UTF-8 explicitly: Windows would otherwise use its legacy code
        # page, which cannot carry Hebrew and other non-Latin transcripts.
        proc = runner(build_command(model_key, exe_path), input=prompt,
                      capture_output=True, encoding="utf-8",
                      errors="replace", timeout=timeout)
    except FileNotFoundError:
        raise ModelError(
            f"{CLIS[model_key]['label']} was not found on this computer. "
            + CLIS[model_key]["install_hint"])
    except subprocess.TimeoutExpired:
        raise ModelError(
            f"{CLIS[model_key]['label']} took longer than "
            f"{timeout // 60} minutes and was stopped. Try again, or "
            "pick another model.")
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if proc.returncode != 0:
        blob = (out + "\n" + err).lower()
        if any(h in blob for h in _LOGIN_HINTS):
            raise ModelError(
                f"{CLIS[model_key]['label']} is installed but not signed "
                f"in. Open a terminal, run `{CLIS[model_key]['exe']}`, "
                "sign in with your plan, then try again here.")
        detail = (err or out)[-400:]
        raise ModelError(
            f"{CLIS[model_key]['label']} stopped with an error"
            + (f": {detail}" if detail else "."))
    if not out:
        raise ModelError(
            f"{CLIS[model_key]['label']} returned an empty reply. "
            "Try again, or pick another model.")
    return out


def run_model(analysis, model_key, timeout=DEFAULT_TIMEOUT,
              runner=subprocess.run, which=shutil.which):
    """One click: digest -> customer's CLI -> parsed scorecard merged
    into the analysis. Retries once with a stricter format instruction
    if the reply is unparseable; then raises ModelError carrying the
    raw reply so the studio can show it."""
    if model_key not in CLIS:
        raise ModelError(f"Unknown model: {model_key}")
    exe_path = which(CLIS[model_key]["exe"])
    if not exe_path:
        raise ModelError(
            f"{CLIS[model_key]['label']} is not installed on this "
            "computer. " + CLIS[model_key]["install_hint"])
    prompt = digester.build_digest(analysis)
    reply = _spawn(model_key, exe_path, prompt, timeout, runner)
    try:
        return digester.import_reply(analysis, reply, model_key)
    except Exception:
        pass  # one retry, stricter format instruction
    reply = _spawn(model_key, exe_path, prompt + STRICT_RETRY,
                   timeout, runner)
    try:
        return digester.import_reply(analysis, reply, model_key)
    except Exception:
        raise ModelError(
            f"{CLIS[model_key]['label']} replied, but not in the "
            "scorecard format Lies Radar can read. Its raw reply is "
            "shown below — nothing was merged into the score.",
            raw_reply=reply)


def run_models(analysis, model_keys, **kwargs):
    """Run one model, or two for compare mode. Returns (analysis,
    errors) — a failing second model never loses the first scorecard."""
    errors = {}
    for key in model_keys[:2]:
        try:
            analysis = run_model(analysis, key, **kwargs)
        except ModelError as exc:
            errors[key] = {"error": str(exc), "raw_reply": exc.raw_reply}
    return analysis, errors
