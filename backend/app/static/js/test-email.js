// Test Email: paste subject + body, get a verdict.
import { predict } from "./api.js";
import { escapeHtml, pct, reportError, setBusy } from "./utils.js";

const SAMPLES = {
  spam: "Subject: You have been selected!!!\n\nCongratulations! You won a FREE $1000 gift card. Click here now to claim your prize before this limited offer expires. No purchase necessary, act now!",
  ham: "Subject: Notes from Tuesday's planning meeting\n\nHi team, attached are the notes from our planning meeting. Please review the action items and send me any corrections before Friday. Thanks!",
};

const state = { text: "", loading: false, result: null };

export function render(container) {
  container.innerHTML = `
    <div class="page-head"><div><h1>Test email</h1><p>Paste the subject and body of an email to check it.</p></div></div>
    <div class="stack">
      <section class="card">
        <label class="field" for="email-text">Email (subject and body)
          <textarea id="email-text" placeholder="Subject: …&#10;&#10;Paste the email here"></textarea>
        </label>
        <div class="row spread" style="margin-top:16px">
          <div class="row">
            <button class="btn btn-sm" type="button" data-sample="spam">Load spam example</button>
            <button class="btn btn-sm" type="button" data-sample="ham">Load normal example</button>
          </div>
          <div class="row"><span class="muted small" id="count" aria-live="off"></span>
            <button class="btn btn-primary" id="analyze" type="button">Analyze</button></div>
        </div>
      </section>
      <section id="result" aria-live="polite"></section>
    </div>`;

  const textarea = container.querySelector("#email-text");
  const analyzeBtn = container.querySelector("#analyze");
  const count = container.querySelector("#count");
  const resultBox = container.querySelector("#result");
  let alive = true;

  textarea.value = state.text;

  function sync() {
    state.text = textarea.value;
    count.textContent = `${textarea.value.length.toLocaleString()} characters`;
    analyzeBtn.disabled = state.loading || !textarea.value.trim();
  }

  function drawResult() {
    const r = state.result;
    if (state.loading) {
      resultBox.innerHTML = '<div class="card"><div class="skeleton" style="height:96px"></div></div>';
      return;
    }
    if (!r) { resultBox.innerHTML = ""; return; }
    const spam = r.label === "spam";
    resultBox.innerHTML = `
      <div class="card result">
        <div class="result-top">
          <span class="stamp ${spam ? "spam" : "ham"}">${spam ? "Spam" : "Not spam"}</span>
          <div><strong style="font-size:1.4rem">${pct(r.confidence)}</strong><div class="muted">confidence</div></div>
        </div>
        <div class="meter ${spam ? "spam" : ""}" role="progressbar" aria-label="Confidence" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(r.confidence * 100)}"><div></div></div>
        ${r.note ? `<p class="notice">${escapeHtml(r.note)}</p>` : ""}
        <div class="kv">
          <div><span>Spam probability</span><strong>${pct(r.spam_probability)}</strong></div>
          <div><span>Latency</span><strong>${Number(r.latency_ms).toFixed(1)} ms</strong></div>
          <div><span>Model</span><strong style="font-size:.95rem">${escapeHtml(r.model)}</strong></div>
        </div>
        <div class="row"><button class="btn" id="reanalyze" type="button">Re-analyze</button></div>
      </div>`;
    // Animate the confidence bar after first paint so the width transition runs.
    requestAnimationFrame(() => requestAnimationFrame(() => {
      const bar = resultBox.querySelector(".meter > div");
      if (bar) bar.style.width = `${Math.round(r.confidence * 100)}%`;
    }));
    resultBox.querySelector("#reanalyze").addEventListener("click", analyze);
  }

  async function analyze() {
    if (state.loading || !textarea.value.trim()) return;
    state.loading = true;
    state.result = null;
    setBusy(analyzeBtn, true, "Analyzing…");
    drawResult();
    try {
      const r = await predict(textarea.value);
      if (alive) state.result = r;
    } catch (err) {
      reportError(err);
    } finally {
      state.loading = false;
      if (alive) {
        setBusy(analyzeBtn, false, "Analyze");
        sync();
        drawResult();
      }
    }
  }

  textarea.addEventListener("input", sync);
  textarea.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") analyze(); });
  analyzeBtn.addEventListener("click", analyze);
  container.querySelectorAll("[data-sample]").forEach((b) =>
    b.addEventListener("click", () => { textarea.value = SAMPLES[b.dataset.sample]; sync(); textarea.focus(); })
  );

  sync();
  drawResult();
  return () => { alive = false; };
}
