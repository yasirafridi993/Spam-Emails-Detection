// Dashboard: stat cards + pie (spam vs ham) + line (detections over time).
import { getStats } from "./api.js";
import { emptyState, escapeHtml, pct, reportError, skeletons } from "./utils.js";

const state = { stats: null, charts: [] };

function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function destroyCharts() {
  state.charts.forEach((c) => c.destroy());
  state.charts = [];
}

function drawCharts(container) {
  destroyCharts();
  if (!window.Chart) {
    container.querySelectorAll(".chart-box").forEach((b) => {
      b.innerHTML = '<p class="muted">Charts unavailable: Chart.js could not be loaded from the CDN.</p>';
    });
    return;
  }
  const { stats } = state;
  const text = cssVar("--muted");
  const grid = cssVar("--border");
  const danger = cssVar("--danger");
  const success = cssVar("--success");
  Chart.defaults.color = text;
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;

  state.charts.push(new Chart(container.querySelector("#pie"), {
    type: "doughnut",
    data: { labels: ["Spam", "Not spam"], datasets: [{ data: [stats.spam_detected, stats.ham_detected], backgroundColor: [danger, success], borderColor: cssVar("--surface"), borderWidth: 3 }] },
    options: { maintainAspectRatio: false, cutout: "58%", plugins: { legend: { position: "bottom" } } },
  }));

  state.charts.push(new Chart(container.querySelector("#line"), {
    type: "line",
    data: {
      labels: stats.over_time.map((p) => p.date),
      datasets: [
        { label: "Spam", data: stats.over_time.map((p) => p.spam), borderColor: danger, backgroundColor: danger, tension: 0.3, pointRadius: 3 },
        { label: "Not spam", data: stats.over_time.map((p) => p.ham), borderColor: success, backgroundColor: success, tension: 0.3, pointRadius: 3 },
      ],
    },
    options: {
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: { x: { grid: { color: grid } }, y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: grid } } },
      plugins: { legend: { position: "bottom" } },
    },
  }));
}

function draw(container) {
  const s = state.stats;
  if (!s.total_scanned) {
    container.innerHTML = head() + `<div class="card">${emptyState(
      "No scans yet",
      "Try Test Email to classify your first message.",
      '<a class="btn btn-primary" href="#/test">Test an email</a>'
    )}</div>`;
    return;
  }
  container.innerHTML = head() + `
    <div class="stack">
      <div class="grid-stats">
        <div class="card stat"><span class="value">${s.total_scanned.toLocaleString()}</span><span class="label">Emails scanned</span></div>
        <div class="card stat spam"><span class="value">${pct(s.spam_rate)}</span><span class="label">Spam (${s.spam_detected.toLocaleString()})</span></div>
        <div class="card stat ham"><span class="value">${pct(s.ham_rate)}</span><span class="label">Not spam (${s.ham_detected.toLocaleString()})</span></div>
        <div class="card stat"><span class="value">${pct(s.avg_confidence)}</span><span class="label">Average confidence</span></div>
      </div>
      <div class="grid-2">
        <section class="card" aria-labelledby="pie-h"><h2 id="pie-h">Spam vs not spam</h2><div class="chart-box"><canvas id="pie" role="img" aria-label="Spam ${escapeHtml(s.spam_detected)}, not spam ${escapeHtml(s.ham_detected)}"></canvas></div></section>
        <section class="card" aria-labelledby="line-h"><h2 id="line-h">Detections over time</h2><div class="chart-box"><canvas id="line" role="img" aria-label="Detections per day"></canvas></div></section>
      </div>
    </div>`;
  drawCharts(container);
}

const head = () => '<div class="page-head"><div><h1>Dashboard</h1><p>Everything the model has classified so far.</p></div></div>';

export async function render(container) {
  let alive = true;
  container.innerHTML = head() + `<div class="grid-stats">${skeletons(4, "sk-card")}</div><div class="grid-2" style="margin-top:24px">${skeletons(2, "sk-chart")}</div>`;
  const onTheme = () => state.stats?.total_scanned && drawCharts(container);
  window.addEventListener("theme:changed", onTheme);
  try {
    state.stats = await getStats();
    if (alive) draw(container);
  } catch (err) {
    reportError(err);
    if (alive) container.innerHTML = head() + '<div class="card">' + emptyState("Could not load statistics", err.message) + "</div>";
  }
  return () => {
    alive = false;
    window.removeEventListener("theme:changed", onTheme);
    destroyCharts();
  };
}
