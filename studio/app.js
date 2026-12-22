"use strict";
const $ = id => document.getElementById(id);
let current = null, currentId = null, uploadedId = null;

async function api(path, opts) {
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || r.statusText);
  return data;
}

async function loadLibrary() {
  const items = await api("/api/library");
  $("library").innerHTML = items.map(i =>
    `<li><button data-id="${i.id}">${i.id}</button> — ${i.duration}s,
     cue load ${i.cue_load}, ${i.observations} observations,
     ${i.verdict}</li>`).join("") || "<li>No analyses yet.</li>";
  document.querySelectorAll("#library button").forEach(b =>
    b.onclick = () => openAnalysis(b.dataset.id));
}

async function upload(file) {
  $("status").textContent = "Uploading to this computer…";
  const data = await api("/api/upload", {method: "POST",
    headers: {"X-Filename": file.name}, body: file});
  uploadedId = data.id;
  $("analyze").disabled = false;
  $("status").textContent = `Ready: ${file.name}. Press Analyze.`;
}

$("file").onchange = e => e.target.files[0] && upload(e.target.files[0]);
const drop = $("drop");
drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over");
  const f = e.dataTransfer.files[0]; if (f) upload(f); };

$("analyze").onclick = async () => {
  $("analyze").disabled = true;
  $("status").textContent = "Analyzing locally — transcript, pitch, pauses, face…";
  try {
    const a = await api("/api/analyze", {method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({id: uploadedId,
        transcript_text: $("transcript").value.trim() || null,
        question_end: parseFloat($("question-end").value) || null})});
    show(a, uploadedId);
  } catch (err) { $("status").textContent = "Error: " + err.message; }
  $("analyze").disabled = false;
};

async function openAnalysis(id) { show(await api("/api/analysis/" + id), id); }

function show(a, id) {
  current = a; currentId = id;
  $("upload-panel").hidden = true;
  $("player-panel").hidden = false;
  $("video").src = "/video/" + id;
  $("report-link").href = "/api/report/" + id;
  $("short-disclaimer").textContent = a.short_disclaimer;
  $("disclaimer").textContent = a.disclaimer;
  $("notes").innerHTML = "<b>How this was measured</b><ul>" +
    a.notes.map(n => `<li>${n}</li>`).join("") + "</ul>";
  $("myths").innerHTML = "<b>Myth check</b><ul>" +
    Object.values(a.myths).map(m => `<li>${m}</li>`).join("") + "</ul>";
  $("cue-load").textContent = a.cue_load.label;
  const used = a.cue_load.breakdown.used || {};
  $("score-breakdown").innerHTML =
    Object.entries(used).map(([k, v]) =>
      `${k}: deviation ${v.deviation} × weight ${v.weight} (published effect size)`).join("<br>") +
    `<br><i>${a.cue_load.breakdown.note}</i>`;
  $("pitch-base").textContent = a.pitch
    ? `vs ${a.pitch.baseline_hz} Hz median baseline` : "no pitch measured";
  $("face-info").textContent = a.face_track.length
    ? `${a.face_track.length} face frames tracked (landmarks only)`
    : "Face engine not installed — see notes below. Run scripts/setup.py --install";
  const pose = a.pose_track || [];
  const bodyObs = a.observations.filter(o => o.category);
  $("body-info").textContent = pose.length
    ? `${pose.length} body frames tracked · ${bodyObs.length} body-language ` +
      `observations (Ekman categories, weighted low — stress cues, not proof)`
    : "Body engine not installed — run scripts/setup.py --install " +
      "(pose model downloads in setup, never in-app)";
  $("closeups").innerHTML = "CLOSE-UPS " + a.observations.slice(0, 9).map((o, i) =>
    `<button data-t="${o.start}" title="${o.title}">${String(i + 1).padStart(2, "0")}</button>`).join("");
  document.querySelectorAll("#closeups button").forEach(b =>
    b.onclick = () => closeUp(parseFloat(b.dataset.t)));
  renderScorecards();
  loadModels();
  drawWave();
}

function closeUp(t) {  // freeze-frame / slow close-up like the screenshots
  const v = $("video");
  v.currentTime = Math.max(0, t - 0.4);
  v.playbackRate = 0.5;
  v.play();
  setTimeout(() => { v.pause(); }, 1600);
  setTimeout(() => { v.playbackRate = 1; }, 4000);
}

function drawWave() {
  const c = $("wave"), a = current;
  c.width = c.clientWidth * 2; c.height = 180;
  const ctx = c.getContext("2d"), W = c.width, H = c.height;
  ctx.fillStyle = "#0a1f1a"; ctx.fillRect(0, 0, W, H);
  const dur = a.duration || 1;
  ctx.fillStyle = "rgba(201,138,92,.45)";  // quiet intervals
  a.quiet_intervals.forEach(q =>
    ctx.fillRect(q.start / dur * W, 0, Math.max(2, (q.end - q.start) / dur * W), H));
  ctx.strokeStyle = "#4fae94"; ctx.beginPath();  // waveform peaks
  a.peaks.forEach((p, i) => {
    const x = i * a.peak_bucket_seconds / dur * W, h = p * H * 0.48;
    ctx.moveTo(x, H / 2 - h); ctx.lineTo(x, H / 2 + h);
  });
  ctx.stroke();
  ctx.fillStyle = "#b7f04a";  // observation markers
  a.observations.forEach(o => {
    const x = o.start / dur * W;
    ctx.fillRect(x - 1, 6, 3, 16);
    ctx.fillText(String(o.id).padStart(2, "0"), x - 6, 36);
  });
  const t = $("video").currentTime || 0;  // playhead
  ctx.fillStyle = "#fff"; ctx.fillRect(t / dur * W - 1, 0, 2, H);
}
$("wave").onclick = e => {
  const r = e.target.getBoundingClientRect();
  $("video").currentTime = (e.clientX - r.left) / r.width * current.duration;
};

function nearest(track, t, key) {
  let best = null;
  for (const p of track) if (Math.abs(p.t - t) < 0.3) best = p;
  return best;
}

function tick() {
  if (!current) return;
  const t = $("video").currentTime || 0;
  const mm = String(Math.floor(t / 60)).padStart(2, "0");
  $("clock").textContent =
    `${mm}:${(t % 60).toFixed(2).padStart(5, "0")} / ${current.duration}s`;
  const obs = [...current.observations].reverse().find(o => o.start <= t + 0.05);
  if (obs) {
    $("obs-kicker").textContent =
      `OBSERVATION ${String(obs.id).padStart(2, "0")} · ${obs.start.toFixed(1)}s` +
      (obs.category ? ` · ${obs.category.toUpperCase()}` : "") +
      (obs.contradiction ? " · WORDS VS BODY" : "");
    $("obs-title").textContent = obs.title;
    $("obs-detail").textContent = obs.detail;
    $("obs-meaning").textContent = obs.meaning;
    $("obs-caveat").textContent = obs.caveat;
    $("obs-metric").textContent = obs.metric || "";
  }
  const p = nearest(current.pitch_track, t);
  if (p && current.pitch) {
    $("pitch-now").textContent = Math.round(p.hz);
    const pct = Math.round((p.hz / current.pitch.baseline_hz - 1) * 100);
    $("pitch-pct").textContent = (pct >= 0 ? "+" : "") + pct + "%";
  }
  const words = current.words.filter(w => w.start <= t && w.end >= t - 2.5);
  $("subtitle").textContent = words.slice(-9).map(w => w.word).join(" ");
  drawOverlay(t);
  if (!$("video").paused) drawWave();
  function drawPose(ctx, c, t) {
  // Shoulder / wrist / elbow markers + torso lines from pose landmarks
  // (normalised 0..1 coordinates scaled to the player).
  const p = nearest(current.pose_track || [], t);
  if (!p || !p.landmarks) return;
  const L = p.landmarks, X = n => L[n][0] * c.width, Y = n => L[n][1] * c.height;
  const has = n => L[n] && (L[n][2] == null || L[n][2] >= 0.5);
  ctx.strokeStyle = "rgba(79,174,148,.8)"; ctx.lineWidth = 2;
  [["left_shoulder", "right_shoulder"], ["left_shoulder", "left_elbow"],
   ["left_elbow", "left_wrist"], ["right_shoulder", "right_elbow"],
   ["right_elbow", "right_wrist"], ["left_shoulder", "left_hip"],
   ["right_shoulder", "right_hip"]].forEach(([a, b]) => {
    if (!has(a) || !has(b)) return;
    ctx.beginPath(); ctx.moveTo(X(a), Y(a)); ctx.lineTo(X(b), Y(b));
    ctx.stroke();
  });
  [["left_shoulder", "SHOULDER"], ["right_shoulder", ""],
   ["left_wrist", "HAND"], ["right_wrist", ""]].forEach(([n, label]) => {
    if (!has(n)) return;
    ctx.strokeStyle = "#b7f04a";
    ctx.beginPath(); ctx.arc(X(n), Y(n), 7, 0, Math.PI * 2); ctx.stroke();
    ctx.fillStyle = "#b7f04a"; ctx.font = "11px Inter, sans-serif";
    if (label) ctx.fillText(label, X(n) + 10, Y(n) - 8);
  });
}
requestAnimationFrame(tick);
}

function drawOverlay(t) {
  const c = $("overlay"), v = $("video");
  c.width = v.clientWidth; c.height = v.clientHeight;
  const ctx = c.getContext("2d");
  drawPose(ctx, c, t);  // body markers under the face brackets
  const f = nearest(current.face_track, t);
  if (!f) return;
  // Corner brackets + lens-tilt / mouth labels (screenshot style).
  ctx.strokeStyle = "#b7f04a"; ctx.lineWidth = 2;
  const x = c.width * 0.36, y = c.height * 0.12, w = c.width * 0.28, h = c.height * 0.62, L = 22;
  [[x, y, 1, 1], [x + w, y, -1, 1], [x, y + h, 1, -1], [x + w, y + h, -1, -1]]
    .forEach(([cx, cy, sx, sy]) => {
      ctx.beginPath(); ctx.moveTo(cx + L * sx, cy); ctx.lineTo(cx, cy);
      ctx.lineTo(cx, cy + L * sy); ctx.stroke();
    });
  ctx.fillStyle = "#0a1f1a"; ctx.font = "13px Inter, sans-serif";
  const tilt = f.roll_deg != null ? `${f.roll_deg > 0 ? "+" : ""}${Math.round(f.roll_deg)}°` : "";
  ctx.fillRect(x - 52, y + h * 0.32, 46, 20);
  ctx.fillStyle = "#b7f04a"; ctx.fillText(tilt, x - 46, y + h * 0.32 + 15);
  ctx.fillStyle = "#0a1f1a"; ctx.fillRect(x - 58, y + h * 0.72, 52, 20);
  ctx.fillStyle = "#ffb35c"; ctx.fillText("MOUTH", x - 52, y + h * 0.72 + 15);
  ctx.strokeStyle = "#4fae94"; ctx.beginPath();
  ctx.moveTo(x - 6, y + h * 0.75); ctx.lineTo(x + w * 0.5, y + h * 0.8); ctx.stroke();
  if (f.brow > 0.4) {  // forehead contours when brows raise
    ctx.strokeStyle = "#b7f04a";
    for (let i = 0; i < 3; i++) {
      ctx.beginPath();
      ctx.ellipse(x + w / 2, y + h * (0.22 + i * 0.05), w * 0.34, 8, 0,
                  Math.PI * 1.08, Math.PI * 1.92);
      ctx.stroke();
    }
    ctx.fillStyle = "#b7f04a"; ctx.fillText("CREASES", x + 6, y + h * 0.16);
  }
}
requestAnimationFrame(tick);

async function loadModels() {
  const box = $("model-picker");
  try {
    const d = await api("/api/models");
    box.innerHTML = d.models.map(m => m.installed
      ? `<label class="model-choice"><input type="checkbox"
           class="model-check" value="${m.key}"> ${m.label}
           <small>found on this computer ✓</small></label>`
      : `<div class="model-choice missing">${m.label}
           <small>not found — ${m.install_hint}</small></div>`).join("");
    const first = box.querySelector(".model-check");
    if (first) first.checked = true;
    $("analyze-ai").disabled = !first;
  } catch (err) { box.textContent = "Could not check for AI tools: " + err.message; }
}
$("refresh-models").onclick = loadModels;

$("analyze-ai").onclick = async () => {
  const keys = [...document.querySelectorAll(".model-check:checked")]
    .map(c => c.value).slice(0, 2);
  if (!keys.length) {
    $("ai-status").textContent = "Tick a model first.";
    return;
  }
  $("analyze-ai").disabled = true;
  $("ai-raw").hidden = true;
  $("ai-status").textContent =
    "Your AI is reading the transcript and measurements… " +
    "this can take a minute. Nothing to copy or paste.";
  try {
    const r = await fetch("/api/analyze-with-ai", {method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({id: currentId, models: keys})});
    const a = await r.json().catch(() => ({}));
    if (!r.ok) {
      $("ai-status").textContent = a.error || "The AI step failed.";
      if (a.raw_reply) {
        $("ai-raw").textContent = a.raw_reply;
        $("ai-raw").hidden = false;
      }
    } else {
      show(a, currentId);
      const errs = Object.values(a.model_errors || {});
      $("ai-status").textContent = errs.length
        ? "Done — one model failed: " + errs[0].error
        : "Done. Scorecard below — verdict stays Inconclusive.";
    }
  } catch (err) { $("ai-status").textContent = "Error: " + err.message; }
  $("analyze-ai").disabled = false;
};

$("get-digest").onclick = async () => {
  const d = await api("/api/digest", {method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({id: currentId})});
  $("digest").value =
    `Paste this into ${d.models[$("model").value]}:\n\n` + d.digest;
  $("copy-digest").disabled = false;
};
$("copy-digest").onclick = () => navigator.clipboard.writeText($("digest").value);
$("import-reply").onclick = async () => {
  try {
    const a = await api("/api/import-reply", {method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({id: currentId, model: $("model").value,
        reply: $("reply").value})});
    show(a, currentId);
  } catch (err) { alert(err.message); }
};

function renderScorecards() {
  const cards = current.scorecards || [];
  $("scorecards").innerHTML = cards.map(card => `
    <div class="scorecard"><h3>Verbal scorecard — ${card.model_label}</h3>
    <table><tr><th>CBCA / Reality-Monitoring criterion</th><th>0–2</th>
    <th>Evidence</th></tr>
    ${Object.entries(card.cbca || {}).filter(([, v]) => v && typeof v === "object")
      .map(([k, v]) => `<tr><td>${k.replaceAll("_", " ")}</td><td>${v.score}</td>
        <td><i>${v.evidence || ""}</i></td></tr>`).join("")}
    </table><p>${card.summary || ""}</p></div>`).join("");
}

$("back").onclick = () => {
  $("player-panel").hidden = true;
  $("upload-panel").hidden = false;
  $("video").pause(); current = null;
  loadLibrary();
};
loadLibrary();
