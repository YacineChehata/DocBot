// Client HTTP du front-end : ajoute le jeton JWT et traduit les erreurs du back-end.
const BASE = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");
const TOKEN_KEY = "docbot_token";

export const storage = {
  get(key) {
    try { return localStorage.getItem(key); } catch { return null; }
  },
  set(key, value) {
    try { value == null ? localStorage.removeItem(key) : localStorage.setItem(key, value); } catch { /* ignoré */ }
  },
};

export const getToken = () => storage.get(TOKEN_KEY);
export const setToken = (t) => storage.set(TOKEN_KEY, t);

export class ApiError extends Error {
  constructor(status, message, code) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function errorMessage(status, data) {
  if (data?.detail) {
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) {
      return data.detail.map((d) => `${d.loc?.slice(-1)[0] ?? "champ"} : ${d.msg}`).join(" · ");
    }
  }
  if (status === 0) return "Serveur injoignable. Vérifiez que le back-end est démarré.";
  return `Erreur inattendue (HTTP ${status}).`;
}

export async function api(path, { method = "GET", body, form, raw } = {}) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      headers,
      body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
    });
  } catch {
    throw new ApiError(0, errorMessage(0));
  }
  if (res.status === 401 && token) {
    setToken(null);
    window.dispatchEvent(new Event("docbot:logout"));
  }
  if (!res.ok) {
    let data = null;
    try { data = await res.json(); } catch { /* corps non JSON */ }
    throw new ApiError(res.status, errorMessage(res.status, data), data?.error);
  }
  if (raw) return res;
  return res.status === 204 ? null : res.json();
}
