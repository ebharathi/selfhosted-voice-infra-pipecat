// Thin fetch wrapper: cookies (credentials: 'include') carry the auth
// session, one silent refresh retry on 401 before giving up.

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8765";

export class AuthError extends Error {}

async function request(path, options = {}, _retried = false) {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    ...options,
  });

  if (res.status === 401) {
    if (_retried) throw new AuthError("Not authenticated");
    const refreshed = await fetch(`${API_BASE}/api/auth/refresh`, {
      method: "POST",
      credentials: "include",
    });
    if (!refreshed.ok) throw new AuthError("Not authenticated");
    return request(path, options, true);
  }

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed: ${res.status}`);
  }

  return res.status === 204 ? null : res.json();
}

const post = (path, body) => request(path, { method: "POST", body: JSON.stringify(body) });
const put = (path, body) => request(path, { method: "PUT", body: JSON.stringify(body) });

export const api = {
  login: (email, password, code) => post("/api/auth/login", { email, password, code }),
  logout: () => post("/api/auth/logout"),
  me: () => request("/api/auth/me"),

  listOrganizations: () => request("/api/organizations"),
  createOrganization: (name) => post("/api/organizations", { name }),
  getOrganization: (id) => request(`/api/organizations/${id}`),
  setTwilioCredentials: (id, body) => put(`/api/organizations/${id}/twilio`, body),
  connectTwilio: (id) => post(`/api/organizations/${id}/twilio/connect`),

  listSquads: (orgId) => request(`/api/organizations/${orgId}/squads`),
  createSquad: (orgId, body) => post(`/api/organizations/${orgId}/squads`, body),
  updateSquad: (orgId, squadId, body) => put(`/api/organizations/${orgId}/squads/${squadId}`, body),

  listNodes: (squadId) => request(`/api/squads/${squadId}/nodes`),
  createNode: (squadId, body) => post(`/api/squads/${squadId}/nodes`, body),

  listTools: (orgId) => request(`/api/organizations/${orgId}/tools`),
  createTool: (orgId, body) => post(`/api/organizations/${orgId}/tools`, body),
};
