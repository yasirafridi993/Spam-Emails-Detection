// Scan Inbox: connect Gmail, list messages, scan, filter, optionally label spam.
import * as api from "./api.js";
import { badge, emptyState, escapeHtml, fmtDate, pct, reportError, setBusy, skeletons, toast } from "./utils.js";

const CHUNK = 10;

const state = {
  status: null,
  email: "",
  messages: [],
  selected: new Set(),
  verdicts: new Map(), // id -> {label, confidence, spam_probability}
  filter: "all",
  loading: false,
  scanning: false,
  progress: "",
  summary: null,
};

function senderName(raw) {
  const m = /^\s*"?([^"<]*?)"?\s*<([^>]+)>\s*$/.exec(raw || "");
  return m ? m[1].trim() || m[2] : raw || "(unknown sender)";
}

const visible = () =>
  state.messages.filter((m) => {
    const v = state.verdicts.get(m.id);
    return state.filter === "all" || v?.label === state.filter;
  });

export async function render(container, { query = {} } = {}) {
  let alive = true;

  // ---------- results of the OAuth round-trip
  if (query.connected) {
    toast("Gmail connected.", "success");
    window.dispatchEvent(new CustomEvent("gmail:changed"));
  }
  if (query.error) toast(query.error, "error");
  if (query.connected || query.error) history.replaceState(null, "", `${location.pathname}${location.search}#/scan-inbox`);

  const head = (right = "") => `
    <div class="page-head"><div><h1>Scan inbox</h1>
    <p>${state.status?.connected ? `Connected as <strong>${escapeHtml(state.email)}</strong>` : "Check your own Gmail messages for spam."}</p></div>${right}</div>`;

  // ---------- not connected
  function drawConnect() {
    const configured = state.status?.configured;
    container.innerHTML = head() + `
      <div class="card">
        <div class="empty">
          <h2>Connect your Gmail</h2>
          <p>SpamGuard asks for read-only access. Tokens stay on the server and are never sent to your browser.</p>
          ${configured ? "" : '<p class="notice">Gmail sign-in is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in backend/.env, then restart the server.</p>'}
          <button class="btn btn-primary" id="connect" type="button" ${configured ? "" : "disabled"}>Connect Gmail</button>
        </div>
      </div>`;
    container.querySelector("#connect").addEventListener("click", async (e) => {
      setBusy(e.currentTarget, true, "Redirecting…");
      try {
        const { url } = await api.gmailAuthUrl();
        window.location.href = url;
      } catch (err) {
        reportError(err);
        setBusy(e.currentTarget, false, "Connect Gmail");
      }
    });
  }

  // ---------- connected
  function drawInbox() {
    container.innerHTML = head('<div class="row"><button class="btn" id="refresh" type="button">Refresh</button></div>') + `
      <div class="stack">
        <div class="row spread">
          <div class="row" id="actions">
            <button class="btn" id="select-all" type="button"></button>
            <button class="btn btn-primary" id="scan-selected" type="button"></button>
            <button class="btn" id="scan-all" type="button">Scan all (last 50)</button>
            <button class="btn btn-danger" id="label" type="button" hidden>Apply Gmail SPAM label</button>
          </div>
          <div class="segmented" role="group" aria-label="Filter by verdict">
            <button type="button" data-filter="all">All</button>
            <button type="button" data-filter="spam">Spam</button>
            <button type="button" data-filter="ham">Ham</button>
          </div>
        </div>
        <div class="card summary" id="summary" hidden aria-live="polite"></div>
        <div id="table-host"></div>
      </div>`;

    const $ = (s) => container.querySelector(s);
    $("#refresh").addEventListener("click", () => loadMessages());
    $("#select-all").addEventListener("click", () => {
      const rows = visible();
      const all = rows.length > 0 && rows.every((m) => state.selected.has(m.id));
      rows.forEach((m) => (all ? state.selected.delete(m.id) : state.selected.add(m.id)));
      drawTable();
    });
    $("#scan-selected").addEventListener("click", () => scan([...state.selected]));
    $("#scan-all").addEventListener("click", () => scan(state.messages.map((m) => m.id)));
    $("#label").addEventListener("click", labelSpam);
    container.querySelectorAll("[data-filter]").forEach((b) =>
      b.addEventListener("click", () => { state.filter = b.dataset.filter; drawTable(); })
    );
    drawTable();
  }

  function updateToolbar() {
    const $ = (s) => container.querySelector(s);
    if (!$("#actions")) return;
    const rows = visible();
    const allSelected = rows.length > 0 && rows.every((m) => state.selected.has(m.id));
    const busy = state.scanning || state.loading;
    $("#select-all").textContent = allSelected ? "Clear selection" : "Select all";
    $("#select-all").disabled = busy || !rows.length;
    $("#scan-selected").textContent = state.scanning && state.progress ? state.progress : `Scan selected (${state.selected.size})`;
    $("#scan-selected").disabled = busy || state.selected.size === 0;
    $("#scan-all").disabled = busy || !state.messages.length;
    const spamCount = [...state.verdicts.values()].filter((v) => v.label === "spam").length;
    const label = $("#label");
    label.hidden = !state.status?.can_label;
    label.disabled = busy || spamCount === 0;
    container.querySelectorAll("[data-filter]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.filter === state.filter)));
    const all = $("#table-host input[data-all]");
    if (all) { all.checked = allSelected; all.indeterminate = !allSelected && rows.some((m) => state.selected.has(m.id)); }
  }

  function drawSummary() {
    const box = container.querySelector("#summary");
    if (!box) return;
    const s = state.summary;
    box.hidden = !s;
    if (s) {
      box.innerHTML = `<span>Scanned <strong>${s.total}</strong></span><span class="muted">Spam <strong>${s.spam}</strong></span><span class="muted">Not spam <strong>${s.ham}</strong></span>
        <span class="muted">Average confidence <strong>${pct(s.avgConfidence)}</strong></span>${s.errors ? `<span class="notice">${s.errors} failed</span>` : ""}`;
    }
  }

  function drawTable() {
    const host = container.querySelector("#table-host");
    if (!host) return;
    if (state.loading) { host.innerHTML = skeletons(6, "sk-row"); updateToolbar(); return; }
    const rows = visible();
    if (!rows.length) {
      host.innerHTML = `<div class="card">${state.messages.length
        ? emptyState("Nothing matches this filter", "Scan some messages or switch the filter back to All.")
        : emptyState("No messages found", "Your inbox query returned no messages.")}</div>`;
      updateToolbar();
      drawSummary();
      return;
    }
    host.innerHTML = `<div class="table-wrap"><table>
      <caption class="visually-hidden">Inbox messages</caption>
      <thead><tr><th><input type="checkbox" data-all aria-label="Select all visible messages"></th><th>Sender</th><th>Subject</th><th class="nowrap">Date</th><th>Snippet</th><th>Verdict</th></tr></thead>
      <tbody>${rows.map((m) => {
        const v = state.verdicts.get(m.id);
        const sel = state.selected.has(m.id);
        return `<tr data-id="${escapeHtml(m.id)}" class="${sel ? "is-selected" : ""}">
          <td><input type="checkbox" data-row ${sel ? "checked" : ""} aria-label="Select message: ${escapeHtml(m.subject)}"></td>
          <td class="clip" title="${escapeHtml(m.sender)}"><div>${escapeHtml(senderName(m.sender))}</div></td>
          <td class="clip" title="${escapeHtml(m.subject)}"><div>${escapeHtml(m.subject)}</div></td>
          <td class="nowrap muted small">${escapeHtml(fmtDate(m.date))}</td>
          <td class="clip muted"><div>${escapeHtml(m.snippet)}</div></td>
          <td class="nowrap">${v ? `${badge(v.label)} <span class="muted small">${pct(v.confidence, 0)}</span>` : badge(null)}</td></tr>`;
      }).join("")}</tbody></table></div>`;

    host.querySelector("input[data-all]").addEventListener("change", (e) => {
      rows.forEach((m) => (e.target.checked ? state.selected.add(m.id) : state.selected.delete(m.id)));
      drawTable();
    });
    host.querySelectorAll("input[data-row]").forEach((box) =>
      box.addEventListener("change", () => {
        const tr = box.closest("tr");
        if (box.checked) state.selected.add(tr.dataset.id);
        else state.selected.delete(tr.dataset.id);
        tr.classList.toggle("is-selected", box.checked);
        updateToolbar();
      })
    );
    updateToolbar();
    drawSummary();
  }

  // ---------- actions
  async function loadMessages() {
    state.loading = true;
    state.summary = null;
    drawTable();
    try {
      const data = await api.gmailMessages({ maxResults: 50, q: "in:inbox" });
      if (!alive) return;
      state.email = data.email;
      state.messages = data.messages;
      state.selected = new Set();
      state.verdicts = new Map(data.messages.filter((m) => m.verdict).map((m) => [m.id, m.verdict]));
    } catch (err) {
      reportError(err);
      if (err.status === 401 && alive) {
        state.status = { ...state.status, connected: false };
        window.dispatchEvent(new CustomEvent("gmail:changed"));
        drawConnect();
        return;
      }
    } finally {
      state.loading = false;
    }
    if (alive) drawTable();
  }

  async function scan(ids) {
    if (!ids.length || state.scanning) return;
    state.scanning = true;
    const total = { total: 0, spam: 0, ham: 0, errors: 0, conf: 0 };
    let failed = false;
    try {
      for (let i = 0; i < ids.length && alive; i += CHUNK) {
        state.progress = `Scanning ${Math.min(i + CHUNK, ids.length)}/${ids.length}…`;
        updateToolbar();
        const res = await api.gmailScan(ids.slice(i, i + CHUNK));
        res.results.forEach((r) => {
          if (r.label) state.verdicts.set(r.id, { label: r.label, confidence: r.confidence, spam_probability: r.spam_probability });
        });
        total.total += res.stats.total;
        total.spam += res.stats.spam;
        total.ham += res.stats.ham;
        total.errors += res.stats.errors;
        total.conf += res.stats.avg_confidence * (res.stats.spam + res.stats.ham);
        if (alive) drawTable();
      }
    } catch (err) {
      failed = true;
      reportError(err);
      if (err.status === 401 && alive) {
        window.dispatchEvent(new CustomEvent("gmail:changed"));
        state.status = { ...state.status, connected: false };
        state.scanning = false;
        drawConnect();
        return;
      }
    } finally {
      state.scanning = false;
      state.progress = "";
    }
    const ok = total.spam + total.ham;
    state.summary = total.total ? { total: total.total, spam: total.spam, ham: total.ham, errors: total.errors, avgConfidence: ok ? total.conf / ok : 0 } : null;
    if (alive) {
      drawTable();
      if (!failed) toast(`Scanned ${total.total} message${total.total === 1 ? "" : "s"}: ${total.spam} spam.`, "success");
    }
  }

  async function labelSpam() {
    const ids = [...state.verdicts].filter(([, v]) => v.label === "spam").map(([id]) => id);
    if (!ids.length) return;
    if (!window.confirm(`Move ${ids.length} flagged message${ids.length === 1 ? "" : "s"} to Gmail Spam?`)) return;
    const btn = container.querySelector("#label");
    setBusy(btn, true, "Applying…");
    try {
      const res = await api.gmailLabelSpam(ids.slice(0, 100));
      toast(`Moved ${res.labeled} message${res.labeled === 1 ? "" : "s"} to Spam.`, "success");
      if (alive) await loadMessages();
    } catch (err) {
      reportError(err);
    } finally {
      if (alive) { setBusy(btn, false, "Apply Gmail SPAM label"); updateToolbar(); }
    }
  }

  // ---------- boot
  container.innerHTML = head() + skeletons(4, "sk-row");
  try {
    state.status = await api.gmailStatus();
  } catch (err) {
    reportError(err);
    container.innerHTML = head() + `<div class="card">${emptyState("Could not check Gmail", err.message)}</div>`;
    return () => { alive = false; };
  }
  if (!alive) return () => {};
  if (!state.status.connected) {
    drawConnect();
  } else {
    if (state.email !== (state.status.email || "")) {
      // A different mailbox than last time: drop cached rows and verdicts.
      Object.assign(state, { messages: [], selected: new Set(), verdicts: new Map(), summary: null, filter: "all" });
    }
    state.email = state.status.email || "";
    drawInbox();
    if (!state.messages.length) await loadMessages();
  }
  return () => { alive = false; };
}
