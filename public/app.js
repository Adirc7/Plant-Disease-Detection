"use strict";

// Vercel rejects request bodies above 4.5 MB, so photos are resized in the browser first.
const MAX_SIDE = 512;
const JPEG_QUALITY = 0.92;

const $ = (id) => document.getElementById(id);
const els = {
  input: $("file-input"), dropzone: $("dropzone"), dropEmpty: $("drop-empty"), preview: $("preview"),
  analyze: $("analyze-btn"), clear: $("clear-btn"), uploadError: $("upload-error"),
  samples: $("sample-list"), crops: $("crop-list"),
  empty: $("result-empty"), loading: $("result-loading"), result: $("result"),
  feedback: $("feedback"), feedbackForm: $("feedback-form"), actualLabel: $("actual-label"), feedbackMsg: $("feedback-msg"),
  historySection: $("history-section"), historyBody: $("history-body"), stats: $("stats"),
};

const state = { blob: null, previewUrl: null, predictionId: null, classes: [], crops: [] };

const pct = (x) => `${(x * 100).toFixed(x >= 0.995 || x < 0.1 ? 0 : 1)}%`;
const escapeHtml = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, options) {
  const res = await fetch(path, options);
  let body = null;
  try { body = await res.json(); } catch { /* non-JSON error page */ }
  if (!res.ok) {
    const detail = body && typeof body.detail === "string" ? body.detail : `Request failed (${res.status}).`;
    throw new Error(res.status === 413 ? "The image is too large. Please choose a smaller photo." : detail);
  }
  return body;
}

// ---------------------------------------------------------------- image handling
async function resizeToJpeg(file) {
  let source;
  try {
    source = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    source = await new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error("This file could not be read as an image."));
      img.src = URL.createObjectURL(file);
    });
  }
  const w = source.width, h = source.height;
  const scale = Math.min(1, MAX_SIDE / Math.max(w, h));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(w * scale));
  canvas.height = Math.max(1, Math.round(h * scale));
  const ctx = canvas.getContext("2d");
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  ctx.fillStyle = "#ffffff"; // transparent areas become white (same as the server)
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("Could not process this image."))), "image/jpeg", JPEG_QUALITY));
}

async function handleFile(file) {
  hideError();
  if (!file) return;
  if (!file.type.startsWith("image/")) {
    showError("Please choose an image file (JPG, PNG, WEBP or BMP).");
    return;
  }
  try {
    state.blob = await resizeToJpeg(file);
  } catch (err) {
    showError(err.message || "This file could not be read as an image.");
    return;
  }
  if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
  state.previewUrl = URL.createObjectURL(state.blob);
  els.preview.src = state.previewUrl;
  els.preview.hidden = false;
  els.dropEmpty.hidden = true;
  els.analyze.disabled = false;
  els.clear.hidden = false;
  showPanel("empty");
}

function clearSelection() {
  state.blob = null;
  els.input.value = "";
  els.preview.hidden = true;
  els.preview.removeAttribute("src");
  els.dropEmpty.hidden = false;
  els.analyze.disabled = true;
  els.clear.hidden = true;
  hideError();
  showPanel("empty");
}

// ---------------------------------------------------------------- prediction
async function analyze() {
  if (!state.blob) return;
  hideError();
  showPanel("loading");
  els.analyze.disabled = true;
  const form = new FormData();
  form.append("file", state.blob, "leaf.jpg");
  try {
    const data = await api("/api/predict", { method: "POST", body: form });
    renderResult(data);
    loadHistory();
  } catch (err) {
    showPanel("empty");
    showError(err.message || "Something went wrong. Please try again.");
  } finally {
    els.analyze.disabled = false;
  }
}

const ICONS = {
  healthy: '<svg viewBox="0 0 24 24"><path d="M4.5 12.5 9.5 17.5 19.5 6.5"/></svg>',
  diseased: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.6v.1"/></svg>',
  not_leaf: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M5.8 5.8 18.2 18.2"/></svg>',
};
const VERDICTS = {
  healthy: { icon: ICONS.healthy, text: "Healthy" },
  diseased: { icon: ICONS.diseased, text: "Diseased" },
  not_leaf: { icon: ICONS.not_leaf, text: "Not a leaf photo" },
};

function renderResult(d) {
  const status = d.verdict.status;
  const v = VERDICTS[status] || { icon: "", text: status };
  const tag = $("verdict");
  tag.className = `tag ${status}`;
  void tag.offsetWidth;            // restart the "tag swings in" animation for every new result
  tag.classList.add("swing");
  $("verdict-icon").innerHTML = v.icon;
  $("verdict-text").textContent = v.text;
  const conf = d.verdict.confidence;  // null when the leaf-photo check stopped the image before the model
  $("verdict-conf").hidden = conf == null;
  $("verdict-bar-wrap").hidden = conf == null;
  $("verdict-bar").style.width = "0";
  if (conf != null) {
    $("verdict-pct").textContent = pct(conf);
    requestAnimationFrame(() => { $("verdict-bar").style.width = `${conf * 100}%`; });
  }

  const notLeaf = status === "not_leaf";
  $("not-leaf").hidden = !notLeaf;
  $("leaf-details").hidden = notLeaf;
  $("low-conf").hidden = notLeaf || !d.low_confidence;
  const cropList = state.crops.join(", ") || "see the list of supported plants";
  if (notLeaf) {
    $("not-leaf-msg").textContent = d.not_leaf.message;
    $("not-leaf-crops").textContent = cropList;
    state.predictionId = null;
    $("meta").textContent = d.not_leaf.code === "model"
      ? `Model ${d.model_version}, analysed in ${d.inference_ms} ms`
      : "Stopped by the quick leaf-photo check, so the disease model was not run.";
    showResultPanel();
    return;
  }
  $("low-conf-crops").textContent = cropList;

  const p = d.prediction;
  $("pred-name").textContent = `${p.disease} (${pct(p.confidence)})`;
  $("pred-crop").textContent = p.crop;
  $("pred-cause").textContent = d.info.cause;
  $("cause-row").hidden = !d.info.cause;
  $("pred-desc").textContent = d.info.description;
  $("pred-desc").hidden = !d.info.description;
  $("tips").innerHTML = d.info.tips.map((t) => `<li>${escapeHtml(t)}</li>`).join("");
  $("tips-box").hidden = d.info.tips.length === 0;

  $("top3").innerHTML = d.top3.map((c) => `
    <li><span class="name">${escapeHtml(c.display_name)}</span><span>${pct(c.confidence)}</span>
      <div class="bar"><div class="bar-fill" style="width:${(c.confidence * 100).toFixed(1)}%"></div></div></li>`).join("");

  state.predictionId = d.saved ? d.id : null;
  els.feedback.hidden = !state.predictionId;
  els.feedbackForm.hidden = true;
  els.feedbackMsg.hidden = true;
  els.feedback.querySelectorAll("button[data-correct]").forEach((b) => { b.disabled = false; b.classList.remove("selected"); });

  $("meta").textContent = `Model ${d.model_version}, analysed in ${d.inference_ms} ms`;
  showResultPanel();
}

function showResultPanel() {
  showPanel("result");
  // On phones the result card is below the upload card: bring it into view.
  if (window.matchMedia("(max-width: 860px)").matches) {
    $("result-title").scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

// ---------------------------------------------------------------- feedback
async function sendFeedback(correct, actualLabel) {
  if (!state.predictionId) return;
  try {
    await api(`/api/predictions/${encodeURIComponent(state.predictionId)}/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ correct, actual_label: actualLabel || null }),
    });
    els.feedbackForm.hidden = true;
    els.feedbackMsg.textContent = "Thanks! Your feedback helps improve the model.";
    els.feedbackMsg.hidden = false;
    els.feedback.querySelectorAll("button[data-correct]").forEach((b) => { b.disabled = true; });
    loadHistory();
  } catch (err) {
    els.feedbackMsg.textContent = err.message;
    els.feedbackMsg.hidden = false;
  }
}

// ---------------------------------------------------------------- history & stats
async function loadHistory() {
  try {
    const [hist, stats] = await Promise.all([api("/api/history?limit=10"), api("/api/stats")]);
    if (!hist.enabled) { els.historySection.hidden = true; return; }
    els.historySection.hidden = false;
    const fb = stats.feedback;
    els.stats.innerHTML = [
      ["Total checks", stats.total],
      ["Healthy", stats.healthy],
      ["Diseased", stats.diseased],
      ["Users say correct", fb.accuracy == null ? "—" : `${Math.round(fb.accuracy * 100)}% (${fb.total})`],
    ].map(([lbl, num]) => `<div class="stat"><div class="num">${escapeHtml(num)}</div><div class="lbl">${lbl}</div></div>`).join("");
    els.historyBody.innerHTML = hist.items.length ? hist.items.map((r) => `
      <tr>
        <td>${escapeHtml(new Date(r.created_at).toLocaleString())}</td>
        <td><span class="pill ${escapeHtml(r.verdict)}">${r.verdict === "healthy" ? "Healthy" : "Diseased"}</span></td>
        <td>${escapeHtml(r.display_name)}${r.low_confidence ? " <span class='muted'>(not sure)</span>" : ""}</td>
        <td>${pct(r.confidence)}</td>
        <td>${r.feedback ? (r.feedback.correct ? "👍" : "👎") : "—"}</td>
      </tr>`).join("") : `<tr><td colspan="5" class="muted">No predictions yet.</td></tr>`;
  } catch {
    els.historySection.hidden = true; // history is optional; never block the main feature
  }
}

// ---------------------------------------------------------------- setup
async function loadClasses() {
  try {
    const data = await api("/api/classes");
    state.classes = data.classes;
    state.crops = data.crops;
    els.crops.innerHTML = data.crops.map((c) => `<span class="chip">${escapeHtml(c)}</span>`).join("");
    els.actualLabel.innerHTML = `<option value="">I'm not sure / another plant</option>` +
      data.classes.map((c) => `<option value="${escapeHtml(c.label)}">${escapeHtml(c.display_name)}</option>`).join("");
  } catch {
    els.crops.innerHTML = `<span class="chip muted">Could not load the plant list</span>`;
  }
  try {
    const h = await api("/api/health");
    $("model-version").textContent = `Model ${h.model_version} (${h.num_classes} classes)`;
  } catch { /* footer detail only */ }
}

async function loadSamples() {
  try {
    const samples = await (await fetch("/samples/samples.json")).json();
    els.samples.innerHTML = samples.map((s, i) => {
      const name = s.file.replace(/\.jpg$/, "").replace(/-/g, " ");
      return `<button class="sample" type="button" role="listitem" data-i="${i}" title="${escapeHtml(name)}">
        <img src="/samples/${encodeURIComponent(s.file)}" alt="" loading="lazy">${escapeHtml(name)}</button>`;
    }).join("");
    els.samples.querySelectorAll(".sample").forEach((btn) => btn.addEventListener("click", async () => {
      const s = samples[Number(btn.dataset.i)];
      const blob = await (await fetch(`/samples/${encodeURIComponent(s.file)}`)).blob();
      await handleFile(new File([blob], s.file, { type: blob.type || "image/jpeg" }));
      analyze();
    }));
  } catch {
    els.samples.closest(".samples").hidden = true;
  }
}

function showPanel(which) {
  els.empty.hidden = which !== "empty";
  els.loading.hidden = which !== "loading";
  els.result.hidden = which !== "result";
}
function showError(msg) { els.uploadError.textContent = msg; els.uploadError.hidden = false; }
function hideError() { els.uploadError.hidden = true; }

function init() {
  els.input.addEventListener("change", () => handleFile(els.input.files[0]));
  ["dragenter", "dragover"].forEach((ev) => els.dropzone.addEventListener(ev, (e) => {
    e.preventDefault(); els.dropzone.classList.add("dragover");
  }));
  ["dragleave", "drop"].forEach((ev) => els.dropzone.addEventListener(ev, (e) => {
    e.preventDefault(); els.dropzone.classList.remove("dragover");
  }));
  els.dropzone.addEventListener("drop", (e) => handleFile(e.dataTransfer.files[0]));
  els.analyze.addEventListener("click", analyze);
  els.clear.addEventListener("click", clearSelection);
  els.feedback.querySelectorAll("button[data-correct]").forEach((btn) => btn.addEventListener("click", () => {
    const correct = btn.dataset.correct === "true";
    els.feedback.querySelectorAll("button[data-correct]").forEach((b) => b.classList.toggle("selected", b === btn));
    if (correct) sendFeedback(true);
    else { els.feedbackForm.hidden = false; els.actualLabel.focus(); }
  }));
  els.feedbackForm.addEventListener("submit", (e) => { e.preventDefault(); sendFeedback(false, els.actualLabel.value); });

  loadClasses();
  loadSamples();
  loadHistory();
}

init();
