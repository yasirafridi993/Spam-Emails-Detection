// Settings: model info + retrain, Gmail connection, masked .env status, API base URL.
import * as api from "./api.js";
import { escapeHtml, fmtBytes, fmtDate, pct, reportError, setBusy, skeletons, toast } from "./utils.js";

export async function render(container) {
  let alive = true;
  container.innerHTML = `<div class="page-head"><div><h1>Settings</h1><p>Model, Gmail connection and server configuration.</p></div></div><div class="stack">${skeletons(3, "sk-chart")}</div>`;

  let info, gmail;
  try {
    [info, gmail] = await Promise.all([api.settingsInfo(), api.gmailStatus()]);
  } catch (err) {
    reportError(err);
    container.querySelector(".stack").innerHTML = `<div class="card"><p>Could not load settings: ${escapeHtml(err.message)}</p></div>`;
    return () => { alive = false; };
  }
  if (!alive) return () => {};

  function metricsHtml(m) {
    if (!m) return '<p class="muted small">No evaluation metrics for this model (it was loaded from file).</p>';
    return `<div class="kv" style="margin-top:16px">
      <div><span>Accuracy</span><strong>${pct(m.accuracy, 2)}</strong></div>
      <div><span>Precision</span><strong>${pct(m.precision, 2)}</strong></div>
      <div><span>Recall</span><strong>${pct(m.recall, 2)}</strong></div>
      <div><span>F1</span><strong>${pct(m.f1, 2)}</strong></div></div>`;
  }

  function draw() {
    const m = info.model;
    container.innerHTML = `
      <div class="page-head"><div><h1>Settings</h1><p>Model, Gmail connection and server configuration.</p></div></div>
      <div class="stack">
        <section class="card" aria-labelledby="h-model">
          <h2 id="h-model">Model</h2>
          <dl class="info">
            <dt>Loaded from</dt><dd class="mono">${escapeHtml(m.loaded_path)}</dd>
            <dt>Classifier</dt><dd>${escapeHtml(m.classifier)}${m.vectorizer ? ` with ${escapeHtml(m.vectorizer)}` : ""}</dd>
            <dt>scikit-learn</dt><dd>${escapeHtml(m.sklearn_version)}</dd>
            <dt>File size</dt><dd>${escapeHtml(fmtBytes(m.file_size_bytes))}</dd>
            <dt>Source</dt><dd>${m.source === "retrained" ? "Retrained from the dataset" : "Loaded from the saved pickle"}${m.fallback_reason ? ` <span class="muted small">(${escapeHtml(m.fallback_reason)})</span>` : ""}</dd>
            <dt>Loaded at</dt><dd>${escapeHtml(fmtDate(m.loaded_at))}</dd>
          </dl>
          <button class="btn btn-primary" id="retrain" type="button">Retrain model</button>
          ${metricsHtml(m.metrics)}
        </section>

        <section class="card" aria-labelledby="h-gmail">
          <h2 id="h-gmail">Gmail</h2>
          <div class="row spread">
            <div class="row"><span class="dot ${gmail.connected ? "" : "off"}" aria-hidden="true"></span>
              <span>${gmail.connected ? `Connected as <strong>${escapeHtml(gmail.email)}</strong>` : "Not connected"}</span>
              ${gmail.connected ? `<span class="badge muted">${gmail.can_label ? "Read and label" : "Read-only"}</span>` : ""}</div>
            ${gmail.connected
              ? '<button class="btn btn-danger" id="disconnect" type="button">Disconnect</button>'
              : '<a class="btn" href="#/scan-inbox">Go to Scan Inbox</a>'}
          </div>
        </section>

        <section class="card" aria-labelledby="h-env">
          <h2 id="h-env">Environment</h2>
          <p class="muted small" style="margin-bottom:16px">Only whether each variable is set is shown, never its value.</p>
          <ul class="env-list">${Object.entries(info.env).map(([k, v]) =>
            `<li><span class="mono">${escapeHtml(k)}</span><span class="badge ${v ? "ham" : "muted"}">${v ? "Set" : "Not set"}</span></li>`).join("")}</ul>
        </section>

        <section class="card" aria-labelledby="h-api">
          <h2 id="h-api">API base URL</h2>
          <label class="field" for="api-base">Leave empty to use this server
            <input type="url" id="api-base" placeholder="http://localhost:8000" value="${escapeHtml(api.getBase())}" autocomplete="off"></label>
          <div class="row" style="margin-top:16px"><button class="btn" id="save-base" type="button">Save</button>
            <span class="muted small">Stored in this browser only.</span></div>
        </section>
      </div>`;

    container.querySelector("#retrain").addEventListener("click", async (e) => {
      if (!window.confirm("Retrain the model from the dataset? This replaces the saved pickle and can take a few seconds.")) return;
      setBusy(e.currentTarget, true, "Retraining…");
      try {
        const res = await api.retrainModel();
        info.model = res.info;
        toast("Model retrained.", "success");
        if (alive) draw();
      } catch (err) {
        reportError(err);
        if (alive) setBusy(e.currentTarget, false, "Retrain model");
      }
    });

    container.querySelector("#disconnect")?.addEventListener("click", async (e) => {
      setBusy(e.currentTarget, true, "Disconnecting…");
      try {
        gmail = await api.gmailDisconnect();
        window.dispatchEvent(new CustomEvent("gmail:changed"));
        toast("Gmail disconnected.", "success");
        if (alive) draw();
      } catch (err) {
        reportError(err);
        if (alive) setBusy(e.currentTarget, false, "Disconnect");
      }
    });

    container.querySelector("#save-base").addEventListener("click", () => {
      const raw = container.querySelector("#api-base").value.trim();
      if (raw && !/^https?:\/\/[^\s]+$/i.test(raw)) { toast("Enter a full URL such as http://localhost:8000", "error"); return; }
      api.setBase(raw);
      toast(raw ? "API base URL saved." : "Using this server.", "success");
      window.dispatchEvent(new CustomEvent("gmail:changed"));
    });
  }

  draw();
  return () => { alive = false; };
}
