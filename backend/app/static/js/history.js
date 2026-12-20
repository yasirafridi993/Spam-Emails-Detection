// History: paginated past predictions with debounced search and per-row re-run.
import * as api from "./api.js";
import { badge, debounce, emptyState, escapeHtml, fmtDate, pct, reportError, setBusy, skeletons, toast } from "./utils.js";

const state = { page: 1, pageSize: 10, q: "" };

export async function render(container) {
  let alive = true;
  let requestId = 0;

  container.innerHTML = `
    <div class="page-head"><div><h1>History</h1><p>Every email the model has classified.</p></div>
      <label class="field" style="min-width:min(320px,100%)"><span class="visually-hidden">Search history</span>
        <input type="search" id="search" placeholder="Search subject, sender or text" autocomplete="off"></label></div>
    <div id="host"></div>`;
  const host = container.querySelector("#host");
  const search = container.querySelector("#search");
  search.value = state.q;

  async function load() {
    const id = ++requestId;
    host.innerHTML = skeletons(6, "sk-row");
    try {
      const data = await api.getHistory({ page: state.page, pageSize: state.pageSize, q: state.q });
      if (!alive || id !== requestId) return;
      if (data.page > data.pages) { state.page = data.pages; return load(); }
      draw(data);
    } catch (err) {
      reportError(err);
      if (alive && id === requestId) host.innerHTML = `<div class="card">${emptyState("Could not load history", err.message)}</div>`;
    }
  }

  function draw(data) {
    if (!data.items.length) {
      host.innerHTML = `<div class="card">${state.q
        ? emptyState("No matches", `Nothing in the history matches “${state.q}”.`)
        : emptyState("No history yet", "Classified emails will show up here.", '<a class="btn btn-primary" href="#/test">Test an email</a>')}</div>`;
      return;
    }
    host.innerHTML = `
      <div class="table-wrap"><table>
        <caption class="visually-hidden">Past scans</caption>
        <thead><tr><th class="nowrap">Date</th><th>Source</th><th>Email</th><th>Verdict</th><th class="nowrap">Confidence</th><th><span class="visually-hidden">Actions</span></th></tr></thead>
        <tbody>${data.items.map((r) => `
          <tr>
            <td class="nowrap muted small">${escapeHtml(fmtDate(r.created_at))}</td>
            <td class="nowrap muted small">${escapeHtml(r.source)}</td>
            <td class="clip" title="${escapeHtml(r.subject || r.preview)}"><div><strong>${escapeHtml(r.subject || r.preview.slice(0, 80) || "(empty)")}</strong></div>
              <div class="muted small">${escapeHtml(r.sender || r.preview.slice(0, 120))}</div></td>
            <td class="nowrap">${badge(r.label)}</td>
            <td class="nowrap">${pct(r.confidence)}</td>
            <td class="nowrap"><button class="btn btn-sm" type="button" data-rerun="${r.id}" aria-label="Re-run analysis for ${escapeHtml(r.subject || "this email")}">Re-run</button></td>
          </tr>`).join("")}</tbody></table></div>
      <div class="pager">
        <span class="muted small">${data.total.toLocaleString()} result${data.total === 1 ? "" : "s"} · page ${data.page} of ${data.pages}</span>
        <div class="row"><button class="btn btn-sm" id="prev" type="button" ${data.page <= 1 ? "disabled" : ""}>Previous</button>
          <button class="btn btn-sm" id="next" type="button" ${data.page >= data.pages ? "disabled" : ""}>Next</button></div>
      </div>`;
    host.querySelector("#prev").addEventListener("click", () => { state.page -= 1; load(); });
    host.querySelector("#next").addEventListener("click", () => { state.page += 1; load(); });
    host.querySelectorAll("[data-rerun]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        setBusy(btn, true, "Running…");
        try {
          const r = await api.rerunHistory(btn.dataset.rerun);
          toast(`Re-run: ${r.label === "spam" ? "spam" : "not spam"} (${pct(r.confidence, 0)} confidence)`, "success");
          if (alive) { state.page = 1; load(); }
        } catch (err) {
          reportError(err);
          if (alive) setBusy(btn, false, "Re-run");
        }
      })
    );
  }

  const onSearch = debounce(() => { state.q = search.value.trim(); state.page = 1; load(); }, 300);
  search.addEventListener("input", onSearch);

  await load();
  return () => { alive = false; onSearch.cancel(); };
}
