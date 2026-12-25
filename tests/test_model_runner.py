"""v1.1 tests: the AI model runs INSIDE the tool via the customer's
own CLI. Mock CLI = fake executable / injected runner emitting canned
JSON. Run: python3 -m unittest discover tests"""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import cues  # noqa: E402
import model_runner  # noqa: E402

CANNED = {
    "model": "fake",
    "cbca": {"logical_structure": {"score": 1, "evidence": "then we left"},
             "quantity_of_details": {"score": 0, "evidence": ""}},
    "verbal_components": {"immediacy": 0.6, "ambivalence": 0.4,
                          "uncertainty": 0.5, "detail": 0.8},
    "observation_commentary": [{"start": 1.0,
                                "commentary": "could be nerves"}],
    "summary": "Cues cluster early. There is an 87% chance of lying. "
               "Truthfulness: Inconclusive.",
}


def analysis():
    return {
        "duration": 46.9,
        "verdict": cues.VERDICT,
        "transcript": "Look, I mean, you could, you could have a system.",
        "metrics": {"words": 10},
        "pitch": {"baseline_hz": 119},
        "response_latency_seconds": None,
        "observations": [{"start": 1.0, "title": "Repeated words",
                          "detail": "3x", "caveat": "also happens when "
                          "thinking"}],
        "cue_load": {"label": "Low", "score": 0.1, "breakdown": {},
                     "components": {"pitch": 0.2}},
    }


HEBREW = "\u05d4\u05d9\u05d9\u05ea\u05d9 \u05d1\u05d1\u05d9\u05ea"  # "I was at home"

# Stands in for a model CLI: reads the prompt on stdin, and quotes the
# Hebrew line back as evidence only if it arrived intact as UTF-8.
FAKE_CLI = """import json, sys
prompt = sys.stdin.buffer.read().decode("utf-8")
reply = json.loads(%r)
if %r in prompt:
    reply["cbca"]["logical_structure"]["evidence"] = %r
sys.stdout.buffer.write(json.dumps(reply, ensure_ascii=False).encode("utf-8"))
""" % (json.dumps(CANNED), HEBREW, HEBREW)


def write_fake_cli(folder):
    """A real executable for this OS: .cmd on Windows, sh elsewhere."""
    script = os.path.join(folder, "fake_cli.py")
    with open(script, "w", encoding="utf-8") as f:
        f.write(FAKE_CLI)
    if os.name == "nt":
        exe = os.path.join(folder, "claude.cmd")
        body = f'@"{sys.executable}" "{script}"\n'
    else:
        exe = os.path.join(folder, "claude")
        body = f'#!/bin/sh\nexec "{sys.executable}" "{script}"\n'
    with open(exe, "w") as f:
        f.write(body)
    os.chmod(exe, os.stat(exe).st_mode | stat.S_IEXEC)
    return exe


def fake_which(installed=("claude",)):
    return lambda exe: f"/fake/bin/{exe}" if exe in installed else None


class FakeProc:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


class TestDetect(unittest.TestCase):
    def test_detects_installed_and_hints_missing(self):
        found = {m["key"]: m for m in
                 model_runner.detect(which=fake_which(("claude", "gemini")))}
        self.assertTrue(found["claude"]["installed"])
        self.assertTrue(found["gemini"]["installed"])
        self.assertFalse(found["gpt"]["installed"])
        self.assertIn("Install Codex", found["gpt"]["install_hint"])

    def test_headless_commands(self):
        self.assertEqual(model_runner.build_command("claude", "/x/claude"),
                         ["/x/claude", "-p"])
        self.assertIn("exec", model_runner.build_command("gpt", "/x/codex"))
        self.assertIn("-p", model_runner.build_command("gemini", "/x/gemini"))


class TestRunModel(unittest.TestCase):
    def test_spawn_parse_merge_and_strip_lie_percent(self):
        calls = []

        def runner(cmd, input, **kw):
            calls.append((cmd, input))
            return FakeProc(stdout=json.dumps(CANNED))

        a = model_runner.run_model(analysis(), "claude", runner=runner,
                                   which=fake_which())
        self.assertEqual(len(calls), 1)
        self.assertIn("LIES RADAR DIGEST", calls[0][1])
        self.assertIn("CBCA", calls[0][1])
        card = a["scorecards"][0]
        self.assertEqual(card["model"], "claude")
        self.assertNotIn("87%", card["summary"])  # lie-% stripped
        self.assertIn("Inconclusive", card["summary"])
        self.assertEqual(a["verdict"], "Truthfulness: Inconclusive")
        # verbal components merged into cue load
        self.assertIn("detail", a["cue_load"]["components"])
        self.assertIn(a["cue_load"]["label"],
                      ("Low", "Moderate", "Elevated"))

    def test_real_fake_executable_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            exe = write_fake_cli(td)
            a = model_runner.run_model(
                analysis(), "claude",
                which=lambda name: exe if name == "claude" else None)
            self.assertEqual(a["scorecards"][0]["model"], "claude")

    def test_hebrew_transcript_round_trips(self):
        with tempfile.TemporaryDirectory() as td:
            exe = write_fake_cli(td)
            a = analysis()
            a["transcript"] = HEBREW
            a = model_runner.run_model(a, "claude", which=lambda name: exe)
            card = a["scorecards"][0]
            self.assertEqual(card["cbca"]["logical_structure"]["evidence"],
                             HEBREW)

    def test_not_installed_plain_error(self):
        with self.assertRaises(model_runner.ModelError) as ctx:
            model_runner.run_model(analysis(), "gpt",
                                   which=fake_which(("claude",)))
        self.assertIn("not installed", str(ctx.exception))
        self.assertIn("Install Codex", str(ctx.exception))

    def test_not_logged_in_plain_error(self):
        def runner(cmd, **kw):
            return FakeProc(stderr="Error: not authenticated. "
                                   "Please login first.", returncode=1)
        with self.assertRaises(model_runner.ModelError) as ctx:
            model_runner.run_model(analysis(), "claude", runner=runner,
                                   which=fake_which())
        self.assertIn("not signed in", str(ctx.exception))

    def test_timeout_plain_error(self):
        def runner(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
        with self.assertRaises(model_runner.ModelError) as ctx:
            model_runner.run_model(analysis(), "claude", timeout=120,
                                   runner=runner, which=fake_which())
        self.assertIn("took longer", str(ctx.exception))

    def test_unparseable_retries_once_then_shows_raw(self):
        calls = []

        def runner(cmd, input, **kw):
            calls.append(input)
            return FakeProc(stdout="Sorry, no JSON here.")
        with self.assertRaises(model_runner.ModelError) as ctx:
            model_runner.run_model(analysis(), "claude", runner=runner,
                                   which=fake_which())
        self.assertEqual(len(calls), 2)  # original + one strict retry
        self.assertIn("ONLY the JSON object", calls[1])
        self.assertEqual(ctx.exception.raw_reply, "Sorry, no JSON here.")

    def test_retry_recovers(self):
        replies = iter(["nope", json.dumps(CANNED)])

        def runner(cmd, **kw):
            return FakeProc(stdout=next(replies))
        a = model_runner.run_model(analysis(), "claude", runner=runner,
                                   which=fake_which())
        self.assertEqual(len(a["scorecards"]), 1)

    def test_compare_two_one_fails_other_kept(self):
        def runner(cmd, **kw):
            if "codex" in cmd[0]:
                return FakeProc(stderr="boom", returncode=1)
            return FakeProc(stdout=json.dumps(CANNED))
        a, errors = model_runner.run_models(
            analysis(), ["claude", "gpt"], runner=runner,
            which=fake_which(("claude", "codex")))
        self.assertEqual([c["model"] for c in a["scorecards"]], ["claude"])
        self.assertIn("gpt", errors)


if __name__ == "__main__":
    unittest.main()
