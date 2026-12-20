// Hash router, sidebar, theme toggle and Gmail status pill.
import * as api from "./api.js";
import { reportError } from "./utils.js";

const routes = {
  dashboard: () => import("./dashboard.js"),
  test: () => import("./test-email.js"),
  "scan-inbox": () => import("./scan-inbox.js"),
  history: () => import("./history.js"),
  settings: () => import("./settings.js"),
};
const DEFAULT_ROUTE = "dashboard";

const view = document.getElementById("view");
const sidebar = document.getElementById("sidebar");
const backdrop = document.getElementById("backdrop");
const menuBtn = document.getElementById("menu-btn");

let cleanup = null;
let renderToken = 0;

function parseHash() {
  const raw = location.hash.replace(/^#\/?/, "");
  const [path, query = ""] = raw.split("?");
  const name = path in routes ? path : DEFAULT_ROUTE;
  return { name, query: Object.fromEntries(new URLSearchParams(query)) };
}

async function navigate() {
  const { name, query } = parseHash();
  const token = ++renderToken;
  if (typeof cleanup === "function") {
    try { cleanup(); } catch (e) { console.error(e); }
  }
  cleanup = null;
  document.querySelectorAll(".sidebar nav a").forEach((a) => {
    if (a.dataset.route === name) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  closeMenu();
  view.innerHTML = "";
  try {
    const mod = await routes[name]();
    if (token !== renderToken) return;
    const fn = await mod.render(view, { query });
    if (token !== renderToken) {
      if (typeof fn === "function") fn();
      return;
    }
    cleanup = typeof fn === "function" ? fn : null;
    document.title = `${document.querySelector(`.sidebar nav a[data-route="${name}"]`)?.textContent.trim() || "SpamGuard"} · SpamGuard`;
  } catch (err) {
    reportError(err);
    view.innerHTML = '<div class="card empty"><h2>Could not load this page</h2><p>Reload and try again.</p></div>';
  }
}

// ---- mobile menu
function openMenu() {
  sidebar.classList.add("open");
  backdrop.hidden = false;
  menuBtn.setAttribute("aria-expanded", "true");
}
function closeMenu() {
  sidebar.classList.remove("open");
  backdrop.hidden = true;
  menuBtn.setAttribute("aria-expanded", "false");
}
menuBtn.addEventListener("click", () => (sidebar.classList.contains("open") ? closeMenu() : openMenu()));
backdrop.addEventListener("click", closeMenu);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });

// ---- theme
const themeBtn = document.getElementById("theme-toggle");
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem("theme", theme); } catch (e) { /* ignore */ }
  document.getElementById("theme-label").textContent = theme === "dark" ? "Dark theme" : "Light theme";
  themeBtn.setAttribute("aria-label", `Switch to ${theme === "dark" ? "light" : "dark"} theme`);
  window.dispatchEvent(new CustomEvent("theme:changed", { detail: theme }));
}
themeBtn.addEventListener("click", () => applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
applyTheme(document.documentElement.dataset.theme === "light" ? "light" : "dark");

// ---- Gmail pill
async function refreshGmailPill() {
  const pill = document.getElementById("gmail-pill");
  const dot = pill.querySelector(".dot");
  const text = pill.querySelector(".pill-text");
  try {
    const s = await api.gmailStatus();
    dot.classList.toggle("off", !s.connected);
    text.textContent = s.connected ? `Gmail: ${s.email}` : "Gmail: not connected";
  } catch (e) {
    dot.classList.add("off");
    text.textContent = "Gmail: unavailable";
  }
}
window.addEventListener("gmail:changed", refreshGmailPill);

window.addEventListener("hashchange", navigate);
refreshGmailPill();
navigate();
