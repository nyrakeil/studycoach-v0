// studycoach-frontend/lib/api.ts (owner A)
// Every request carries the Supabase access token when a session exists (A-014).
// v1 errors use the envelope {error: {code, message, request_id, details}} (A-018);
// v0 errors use {detail}. Both become an ApiError with a safe message.
import { env } from "./env";
import { getAccessToken, redirectToLogin } from "./auth";

type FetchJsonOptions = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  headers?: Record<string, string>;
};

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public requestId: string | null = null,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type Envelope = { error?: { code?: string; message?: string; request_id?: string; details?: Record<string, unknown> } };

async function toApiError(res: Response): Promise<ApiError> {
  const requestId = res.headers.get("X-Request-ID");
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    // non-JSON error body
  }
  const env1 = (body as Envelope | null)?.error;
  if (env1 && typeof env1.message === "string") {
    return new ApiError(res.status, env1.code ?? "error", env1.message, env1.request_id ?? requestId, env1.details ?? {});
  }
  const detail = (body as { detail?: unknown } | null)?.detail;
  const message = typeof detail === "string" ? detail : res.statusText || `Request failed (${res.status})`;
  return new ApiError(res.status, "error", message, requestId);
}

export async function fetchJson<T>(path: string, opts: FetchJsonOptions = {}): Promise<T> {
  const token = await getAccessToken();
  const res = await fetch(`${env.apiBaseUrl}${path}`, {
    method: opts.method ?? "GET",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(opts.headers ?? {}),
    },
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });

  if (!res.ok) {
    const err = await toApiError(res);
    // v0 and v1 routes both require a verified token (C1, D-040): any 401 means "sign in again".
    if (res.status === 401) redirectToLogin();
    throw err;
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}
