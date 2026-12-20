// Shared helpers: escaping, formatting, toasts, debounce.

const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

/** Escape user-controlled text before putting it into innerHTML. */
export function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
}

export function debounce(fn, wait = 300) {
  let t;
  const wrapped = (...args) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...args), wait);
  };
  wrapped.cancel = () => clearTimeout(t);
  return wrapped;
}

export const pct = (v, digits = 1) => `${((Number(v) || 0) * 100).toFixed(digits)}%`;

export function fmtDate(value) {
  if (!value) return "";
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function fmtBytes(n) {
  if (n == null) return "—";
  return n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;
}

/** Show a toast (auto-dismisses after 3s). type: info | success | error */
export function toast(message, type = "info") {
  const host = document.getElementById("toasts");
  if (!host) return;
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.setAttribute("role", type === "error" ? "alert" : "status");
  el.textContent = message;
  host.appendChild(el);
  setTimeout(() => el.remove(), 3000);
}

export function badge(label) {
  if (label === "spam") return '<span class="badge spam">Spam</span>';
  if (label === "ham") return '<span class="badge ham">Not spam</span>';
  return '<span class="badge muted">Not scanned</span>';
}

export function skeletons(count, cls) {
  return Array.from({ length: count }, () => `<div class="skeleton ${cls}"></div>`).join("");
}

export function emptyState(title, text, actionHtml = "") {
  return `<div class="empty"><h2>${escapeHtml(title)}</h2><p>${escapeHtml(text)}</p>${actionHtml}</div>`;
}

export function setBusy(button, busy, label) {
  button.disabled = busy;
  if (label !== undefined) button.innerHTML = busy ? `<span class="spinner" aria-hidden="true"></span>${escapeHtml(label)}` : escapeHtml(label);
}

/** Report an error from an async action through a toast. */
export function reportError(err) {
  console.error(err);
  toast(err?.message || "Something went wrong.", "error");
}
