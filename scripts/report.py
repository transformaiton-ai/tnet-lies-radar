"""Export the one-page report as HTML (print to PDF from the browser;
if weasyprint is installed, --pdf writes a real PDF). Disclaimer
watermark on every export."""
import argparse
import html
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cues  # noqa: E402


def _esc(s):
    return html.escape(str(s if s is not None else ""))


def build_html(a):
    obs_rows = "".join(
        f"<tr><td>{o['start']:.1f}s</td><td><b>{_esc(o['title'])}</b><br>"
        f"{_esc(o['detail'])}<br><i>{_esc(o['caveat'])}</i></td>"
        f"<td>{_esc(o.get('metric',''))}</td></tr>"
        for o in a["observations"]) or \
        "<tr><td colspan=3>No observations measured.</td></tr>"
    weights = "".join(
        f"<tr><td>{k}</td><td>{v['deviation']}</td><td>{v['weight']}</td></tr>"
        for k, v in a["cue_load"]["breakdown"].get("used", {}).items())
    cards = ""
    for card in a.get("scorecards") or []:
        cbca = "".join(
            f"<tr><td>{_esc(k.replace('_',' '))}</td><td>{_esc(v.get('score'))}"
            f"</td><td><i>{_esc(v.get('evidence',''))}</i></td></tr>"
            for k, v in (card.get("cbca") or {}).items()
            if isinstance(v, dict))
        cards += (f"<h2>Verbal scorecard \u2014 {_esc(card['model_label'])}</h2>"
                  f"<table><tr><th>Criterion</th><th>0\u20132</th>"
                  f"<th>Evidence</th></tr>{cbca}</table>"
                  f"<p>{_esc(card.get('summary',''))}</p>")
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Lies Radar report</title><style>
body{{font-family:Inter,system-ui,sans-serif;max-width:820px;margin:2em auto;
padding:0 1em;color:#14201c;line-height:1.5}}
.watermark{{position:fixed;inset:0;display:flex;align-items:center;
justify-content:center;pointer-events:none;z-index:0}}
.watermark span{{transform:rotate(-24deg);font-size:64px;font-weight:800;
color:rgba(20,120,90,.08);text-align:center}}
main{{position:relative;z-index:1}}
table{{border-collapse:collapse;width:100%;margin:1em 0}}
td,th{{border:1px solid #ccd;padding:.45em .6em;text-align:left;
vertical-align:top}}
.verdict{{background:#0d2b23;color:#eafff5;padding:1em;border-radius:12px}}
.disclaimer{{background:#fff8e6;border:1px solid #e5c15c;padding:1em;
border-radius:12px;font-size:.92em}}
@media print{{.watermark span{{color:rgba(20,120,90,.13)}}}}
</style></head><body>
<div class="watermark"><span>INCONCLUSIVE<br>NOT A LIE DETECTOR</span></div>
<main>
<h1>TNet Lies Radar \u2014 report</h1>
<p>Transformaiton.net \u00b7 ALO measured the face, voice and words locally.</p>
<div class="verdict"><h2>{_esc(a['verdict'])}</h2>
<p>Cue load: <b>{_esc(a['cue_load']['label'])}</b> \u2014 measurable speech
behaviour under load, weighted by published effect sizes. Not a measure of
honesty, not a probability of lying.</p></div>
<h2>How this score works</h2>
<table><tr><th>Component</th><th>Deviation 0\u20131</th>
<th>Weight (effect size)</th></tr>{weights}</table>
<h2>Observation timeline</h2>
<table><tr><th>Time</th><th>Observation + caveat</th><th>Metric</th></tr>
{obs_rows}</table>
{cards}
<h2>Transcript</h2><p>{_esc(a.get('transcript') or '(none)')}</p>
<div class="disclaimer"><b>Disclaimer.</b> {_esc(cues.DISCLAIMER)}</div>
<p><i>{_esc(cues.SHORT_DISCLAIMER)}</i></p>
</main></body></html>"""


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("analysis_json")
    ap.add_argument("--pdf", action="store_true",
                    help="also write PDF (needs weasyprint)")
    args = ap.parse_args()
    a = json.load(open(args.analysis_json, encoding="utf-8"))
    out = os.path.join(os.path.dirname(os.path.abspath(args.analysis_json)),
                       "report.html")
    open(out, "w", encoding="utf-8").write(build_html(a))
    print(out)
    if args.pdf:
        try:
            from weasyprint import HTML
            pdf = out.replace(".html", ".pdf")
            HTML(filename=out).write_pdf(pdf)
            print(pdf)
        except ImportError:
            print("weasyprint not installed: open report.html and use "
                  "Print -> Save as PDF (watermark included).")
