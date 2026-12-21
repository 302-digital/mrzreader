"use strict";

// Demo client for the MRZ service. Frames are captured into memory, cropped to the
// on-screen guide and sent to the API; nothing is stored in the browser or on the server.

const API = new URL("../api/v1/mrz/recognize", location.href).toString();

const MODES = {
  // aspect ratio of the document, share of its height taken by the MRZ, sample MRZ
  passport: {
    ar: 125 / 88, band: "23%",
    sample: "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<\nL898902C36UTO7408122F1204159ZE184226B<<<<<10",
  },
  id: {
    ar: 85.6 / 54, band: "40%",
    sample: "I<UTOD231458907<<<<<<<<<<<<<<<\n7408122F1204159UTO<<<<<<<<<<<6\nERIKSSON<<ANNA<MARIA<<<<<<<<<<",
  },
};

const LABELS = [
  ["document_code", "Document type"],
  ["issuing_country", "Issuing country"],
  ["document_number", "Document number", "document_number"],
  ["surname", "Surname"],
  ["given_names", "Given names"],
  ["nationality", "Nationality"],
  ["birth_date", "Date of birth", "birth_date"],
  ["sex", "Sex"],
  ["expiry_date", "Date of expiry", "expiry_date"],
  ["personal_number", "Personal number", "personal_number"],
  ["optional_data", "Optional data"],
  ["optional_data_1", "Optional data 1"],
  ["optional_data_2", "Optional data 2"],
];

const NOT_FOUND_HINTS = [
  "Move closer so the MRZ fills the highlighted band",
  "Tilt the document slightly to remove glare",
  "Hold the camera parallel to the document",
  "Make sure the lines are in focus and well lit",
];

const MAX_SIDE = 2000;        // longest side of the image sent to the API
const AUTO_LIMIT = 30;        // auto-scan attempts before giving up
const AUTO_PAUSE_MS = 350;

const $ = (id) => document.getElementById(id);
const els = {
  viewfinder: $("viewfinder"), video: $("video"), guide: $("guide"), hint: $("hint"),
  idle: $("idle"), flash: $("flash"), start: $("startCamera"), scan: $("scan"),
  auto: $("auto"), file: $("file"), status: $("status"), result: $("result"),
  badge: $("badge"), format: $("format"), time: $("time"), fields: $("fields"),
  lines: $("lines"), corrections: $("corrections"), copy: $("copy"), clear: $("clear"),
  mrzSample: $("mrzSample"),
};

let stream = null;
let busy = false;
let lastJson = null;
let autoRun = 0;
let hintIndex = 0;

// ---------- document type ----------

function setMode(name) {
  const mode = MODES[name];
  els.viewfinder.dataset.mode = name;
  els.viewfinder.style.setProperty("--ar", mode.ar.toFixed(4));
  els.viewfinder.style.setProperty("--band", mode.band);
  els.mrzSample.textContent = mode.sample;
  for (const b of document.querySelectorAll(".modes button")) {
    b.setAttribute("aria-checked", String(b.dataset.mode === name));
  }
}

for (const b of document.querySelectorAll(".modes button")) {
  b.addEventListener("click", () => setMode(b.dataset.mode));
}

// ---------- camera ----------

async function startCamera() {
  if (!navigator.mediaDevices?.getUserMedia) {
    setStatus("Camera is not available here (it needs HTTPS or localhost). Upload an image instead.", true);
    return;
  }
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
    });
  } catch (e) {
    const messages = {
      NotAllowedError: "Camera access was denied. Allow it in the browser, or upload an image.",
      NotFoundError: "No camera found on this device. Upload an image instead.",
      NotReadableError: "The camera is busy in another app. Close it and try again.",
    };
    setStatus(messages[e.name] || `Cannot start the camera: ${e.message}`, true);
    return;
  }
  els.video.srcObject = stream;
  await els.video.play();
  els.idle.hidden = true;
  els.viewfinder.classList.add("live");
  els.scan.disabled = false;
  setStatus("Camera ready");
}

function stopCamera() {
  if (!stream) return;
  for (const t of stream.getTracks()) t.stop();
  stream = null;
  els.video.srcObject = null;
  els.idle.hidden = false;
  els.viewfinder.classList.remove("live");
  els.scan.disabled = true;
  stopAuto();
}

// Release the camera when the tab is hidden; the user restarts it explicitly.
document.addEventListener("visibilitychange", () => {
  if (document.hidden) stopCamera();
});

// ---------- capture ----------

// Map the on-screen guide to video pixels (the video is shown with object-fit: cover)
// and return a canvas holding just that part of the frame, with a small margin.
function captureGuide() {
  const v = els.video;
  const vw = v.videoWidth, vh = v.videoHeight;
  if (!vw || !vh) return null;
  const box = els.viewfinder.getBoundingClientRect();
  const g = els.guide.getBoundingClientRect();
  const scale = Math.max(box.width / vw, box.height / vh);
  const ox = (box.width - vw * scale) / 2;
  const oy = (box.height - vh * scale) / 2;
  const margin = 0.06;
  let sx = (g.left - box.left - ox) / scale - (g.width / scale) * margin;
  let sy = (g.top - box.top - oy) / scale - (g.height / scale) * margin;
  let sw = (g.width / scale) * (1 + 2 * margin);
  let sh = (g.height / scale) * (1 + 2 * margin);
  sx = Math.max(0, sx); sy = Math.max(0, sy);
  sw = Math.min(vw - sx, sw); sh = Math.min(vh - sy, sh);

  const k = Math.min(1, MAX_SIDE / Math.max(sw, sh));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(sw * k);
  canvas.height = Math.round(sh * k);
  canvas.getContext("2d").drawImage(v, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
  return canvas;
}

function toBlob(canvas) {
  return new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
}

function flash() {
  els.flash.classList.add("on");
  requestAnimationFrame(() => requestAnimationFrame(() => els.flash.classList.remove("on")));
}

// ---------- API ----------

async function recognize(blob, name) {
  const form = new FormData();
  form.append("file", blob, name);
  const res = await fetch(API, { method: "POST", body: form, cache: "no-store", credentials: "omit" });
  let body = null;
  try { body = await res.json(); } catch { /* non-JSON error */ }
  return { status: res.status, body };
}

async function scanOnce() {
  if (busy) return null;
  const canvas = captureGuide();
  if (!canvas) { setStatus("Waiting for the camera…"); return null; }
  busy = true;
  els.viewfinder.classList.add("busy");
  flash();
  try {
    const blob = await toBlob(canvas);
    canvas.width = canvas.height = 0;    // drop the pixels right away
    return await recognize(blob, "frame.jpg");
  } finally {
    busy = false;
    els.viewfinder.classList.remove("busy");
  }
}

function handle(res, { quiet = false } = {}) {
  if (!res) return false;
  const { status, body } = res;
  if (status === 200 && body) {
    showResult(body);
    if (body.valid) {
      els.viewfinder.classList.add("ok");
      setTimeout(() => els.viewfinder.classList.remove("ok"), 1500);
      navigator.vibrate?.(80);
      setStatus("All check digits match");
    } else {
      setStatus("Read, but some check digits do not match: verify the highlighted fields");
    }
    return body.valid;
  }
  const err = body?.detail;
  if (err?.error === "mrz_not_found") {
    const tip = NOT_FOUND_HINTS[hintIndex++ % NOT_FOUND_HINTS.length];
    setHint(tip, true);
    if (!quiet) setStatus("No MRZ found. " + tip, true);
  } else {
    setStatus(err?.message || `Request failed (HTTP ${status})`, true);
  }
  return false;
}

// ---------- auto-scan ----------

async function runAuto() {
  const run = ++autoRun;
  for (let i = 1; i <= AUTO_LIMIT && run === autoRun && stream; i++) {
    setStatus(`Auto-scan: attempt ${i} of ${AUTO_LIMIT}…`);
    let res;
    try { res = await scanOnce(); } catch (e) { setStatus(`Network error: ${e.message}`, true); break; }
    if (run !== autoRun) return;
    if (res && res.status !== 200 && res.body?.detail?.error !== "mrz_not_found") { handle(res); break; }
    if (handle(res, { quiet: true })) { stopAuto(); return; }
    await new Promise((r) => setTimeout(r, AUTO_PAUSE_MS));
  }
  if (run === autoRun) {
    stopAuto();
    if (!els.status.classList.contains("error")) setStatus("Auto-scan stopped. Adjust the document and try again.");
  }
}

function stopAuto() {
  autoRun++;
  els.auto.checked = false;
  setHint(null);
}

// ---------- UI ----------

function setStatus(text, error = false) {
  els.status.textContent = text;
  els.status.classList.toggle("error", error);
}

function setHint(text, warn = false) {
  els.hint.textContent = text || "Fit the document into the frame with the machine-readable lines in the highlighted band";
  els.hint.classList.toggle("warn", warn);
}

function showResult(data) {
  lastJson = data;
  els.result.hidden = false;
  els.badge.textContent = data.valid ? "VALID" : "CHECK FAILED";
  els.badge.className = "badge " + (data.valid ? "ok" : "warn");
  els.format.textContent = data.format;
  els.time.textContent = data.meta ? `${data.meta.elapsed_ms} ms` : "";

  els.fields.replaceChildren();
  for (const [key, label, check] of LABELS) {
    if (!(key in data.fields)) continue;
    const value = data.fields[key];
    if (value === "" && !check) continue;
    const tr = document.createElement("tr");
    const th = document.createElement("th");
    th.textContent = label;
    const td = document.createElement("td");
    td.textContent = value === null || value === "" ? "—" : value;
    if (check && data.checks[check] !== undefined && data.checks[check] !== null) {
      const mark = document.createElement("span");
      const ok = data.checks[check];
      mark.className = "check " + (ok ? "ok" : "bad");
      mark.textContent = ok ? "✓" : "✗ check digit";
      td.append(mark);
    }
    tr.append(th, td);
    els.fields.append(tr);
  }
  if (data.checks.composite !== undefined && data.checks.composite !== null) {
    const tr = document.createElement("tr");
    const th = document.createElement("th");
    th.textContent = "Composite check";
    const td = document.createElement("td");
    const mark = document.createElement("span");
    mark.className = "check " + (data.checks.composite ? "ok" : "bad");
    mark.textContent = data.checks.composite ? "✓" : "✗";
    td.append(mark);
    tr.append(th, td);
    els.fields.append(tr);
  }

  els.lines.textContent = data.lines.join("\n");
  if (data.corrections.length) {
    els.corrections.hidden = false;
    els.corrections.textContent = "Corrected OCR errors: " + data.corrections
      .map((c) => `${c.field} ${c.original} → ${c.corrected}`).join(", ");
  } else {
    els.corrections.hidden = true;
  }
}

function clearResult() {
  lastJson = null;
  els.result.hidden = true;
  els.fields.replaceChildren();
  els.lines.textContent = "";
  setStatus(stream ? "Camera ready" : "");
}

async function sendFile(file) {
  if (!file || !file.type.startsWith("image/")) {
    setStatus("Please choose an image file", true);
    return;
  }
  stopAuto();
  setStatus("Recognizing…");
  els.viewfinder.classList.add("busy");
  try {
    handle(await recognize(file, file.name || "upload"));
  } catch (e) {
    setStatus(`Network error: ${e.message}`, true);
  } finally {
    els.viewfinder.classList.remove("busy");
  }
}

// ---------- events ----------

els.start.addEventListener("click", startCamera);

els.scan.addEventListener("click", async () => {
  stopAuto();
  setStatus("Recognizing…");
  try { handle(await scanOnce()); } catch (e) { setStatus(`Network error: ${e.message}`, true); }
});

els.auto.addEventListener("change", () => {
  if (els.auto.checked) {
    if (!stream) { els.auto.checked = false; setStatus("Start the camera first", true); return; }
    runAuto();
  } else {
    stopAuto();
    setStatus("Auto-scan stopped");
  }
});

els.file.addEventListener("change", () => {
  sendFile(els.file.files[0]);
  els.file.value = "";
});

for (const type of ["dragenter", "dragover"]) {
  els.viewfinder.addEventListener(type, (e) => { e.preventDefault(); els.viewfinder.classList.add("drag"); });
}
for (const type of ["dragleave", "drop"]) {
  els.viewfinder.addEventListener(type, (e) => { e.preventDefault(); els.viewfinder.classList.remove("drag"); });
}
els.viewfinder.addEventListener("drop", (e) => sendFile(e.dataTransfer.files[0]));

els.copy.addEventListener("click", async () => {
  if (!lastJson) return;
  try {
    await navigator.clipboard.writeText(JSON.stringify(lastJson, null, 2));
    setStatus("JSON copied");
  } catch {
    setStatus("Cannot access the clipboard", true);
  }
});

els.clear.addEventListener("click", clearResult);

setMode("passport");
