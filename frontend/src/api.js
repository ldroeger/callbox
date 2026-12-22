// Alle Anfragen laufen über denselben Host (nginx reicht /api an das Backend
// weiter) – funktioniert per IP, mDNS (.local) und über den Hotspot.

const BASE = "/api";

export class ApiError extends Error {
  constructor(status, detail) {
    const msg = typeof detail === "string" ? detail : detail?.message || `Fehler ${status}`;
    super(msg);
    this.status = status;
    this.fields = typeof detail === "object" ? detail?.fields : undefined;
  }
}

let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };

export const token = {
  get: () => localStorage.getItem("cb_token"),
  set: (t) => localStorage.setItem("cb_token", t),
  clear: () => localStorage.removeItem("cb_token"),
};

async function request(method, path, body, { raw = false } = {}) {
  const headers = {};
  const t = token.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  let payload;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let res;
  try {
    res = await fetch(BASE + path, { method, headers, body: payload });
  } catch {
    throw new ApiError(0, "Callbox nicht erreichbar");
  }

  if (res.status === 401 && !path.startsWith("/auth/login")) {
    token.clear();
    onUnauthorized();
  }
  if (!res.ok) {
    let detail = `Fehler ${res.status}`;
    try { detail = (await res.json()).detail ?? detail; } catch { /* kein JSON */ }
    throw new ApiError(res.status, detail);
  }
  if (raw) return res;
  const type = res.headers.get("content-type") || "";
  return type.includes("application/json") ? res.json() : res.text();
}

export const api = {
  get: (p) => request("GET", p),
  post: (p, b) => request("POST", p, b),
  put: (p, b) => request("PUT", p, b),
  patch: (p, b) => request("PATCH", p, b),
  del: (p) => request("DELETE", p),
  blob: async (p) => (await request("GET", p, undefined, { raw: true })).blob(),
};

export async function download(path, filename) {
  const blob = await api.blob(path);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
