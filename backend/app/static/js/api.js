// Centralised fetch wrappers. Every call returns parsed JSON or throws ApiError with the server's message.

export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function getBase() {
  let stored = "";
  try { stored = localStorage.getItem("apiBase") || ""; } catch (e) { /* storage unavailable */ }
  return (stored || window.API_BASE || "").replace(/\/+$/, "");
}

export function setBase(value) {
  try {
    if (value) localStorage.setItem("apiBase", value);
    else localStorage.removeItem("apiBase");
  } catch (e) { /* storage unavailable */ }
}

async function request(path, { method = "GET", body, query } = {}) {
  const qs = query
    ? "?" + new URLSearchParams(Object.entries(query).filter(([, v]) => v !== undefined && v !== null && v !== "")).toString()
    : "";
  let res;
  try {
    res = await fetch(getBase() + path + qs, {
      method,
      credentials: "include",
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    throw new ApiError("Cannot reach the server. Check that it is running and the API base URL is correct.");
  }
  let data = null;
  try { data = await res.json(); } catch (e) { /* empty or non-JSON body */ }
  if (!res.ok) {
    const detail = data && (data.error || (typeof data.detail === "string" ? data.detail : null));
    throw new ApiError(detail || `Request failed (${res.status})`, res.status);
  }
  return data;
}

export const predict = (text) => request("/predict", { method: "POST", body: { text } });
export const predictBatch = (texts) => request("/predict/batch", { method: "POST", body: { texts } });
export const getStats = () => request("/stats");
export const getHistory = ({ page = 1, pageSize = 10, q = "" } = {}) => request("/history", { query: { page, page_size: pageSize, q } });
export const rerunHistory = (id) => request(`/history/${encodeURIComponent(id)}/rerun`, { method: "POST" });
export const gmailStatus = () => request("/gmail/status");
export const gmailAuthUrl = () => request("/gmail/auth-url");
export const gmailMessages = ({ maxResults = 50, q = "in:inbox" } = {}) => request("/gmail/messages", { query: { max_results: maxResults, q } });
export const gmailScan = (messageIds) => request("/gmail/scan", { method: "POST", body: { message_ids: messageIds } });
export const gmailLabelSpam = (messageIds) => request("/gmail/label-spam", { method: "POST", body: { message_ids: messageIds } });
export const gmailDisconnect = () => request("/gmail/disconnect", { method: "POST" });
export const settingsInfo = () => request("/settings/info");
export const retrainModel = () => request("/settings/retrain", { method: "POST" });
