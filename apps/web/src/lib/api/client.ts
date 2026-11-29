// Typed client generated from FastAPI's OpenAPI schema (schema.d.ts is generated: `npm run gen:api`).
import createClient, { type Middleware } from "openapi-fetch";
import type { paths, components } from "./schema";

export type Schemas = components["schemas"];
export type JobRow = Schemas["JobRow"];
export type RunOut = Schemas["RunOut"];

const TOKEN_KEY = "gigbid.token";

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(t: string | null) {
  try {
    if (t) localStorage.setItem(TOKEN_KEY, t);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable: session lasts for this tab only */
  }
}

export class ApiError extends Error {
  constructor(public status: number, message: string, public degraded = false) {
    super(message);
  }
}

const auth: Middleware = {
  onRequest({ request }) {
    const t = getToken();
    if (t) request.headers.set("Authorization", `Bearer ${t}`);
    return request;
  },
};

export const api = createClient<paths>({ baseUrl: "" });
api.use(auth);

/** Unwrap an openapi-fetch result or throw a readable ApiError. */
export async function call<T>(p: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  const { data, error, response } = await p;
  if (error !== undefined || !response.ok) {
    const e = error as { detail?: unknown; degraded?: boolean } | undefined;
    const detail = typeof e?.detail === "string" ? e.detail : Array.isArray(e?.detail) ? "Check the highlighted fields." : response.statusText;
    if (response.status === 401) setToken(null);
    throw new ApiError(response.status, detail || `Request failed (${response.status})`, Boolean(e?.degraded) || response.status === 503);
  }
  return data as T;
}
