// Owner: B
// Client for B's /api/v1 endpoints. Sends the Supabase access token as a Bearer token.
// Interim until A's lib/api.ts adds bearer injection and typed errors (A-012/A-030); then switch to it.
import { env } from "@/lib/env";
import { supabase } from "@/lib/supabaseClient";
import type { components } from "@/lib/api-types";

type S = components["schemas"];
export type DocumentOut = S["DocumentOut"];
export type ConceptOut = S["ConceptOut"];
export type ConceptDetail = S["ConceptDetail"];
export type AssessmentPublic = S["AssessmentPublic"];
export type SubmissionResult = S["SubmissionResult"];
export type Recommendation = S["Recommendation"];
export type PracticeNext = S["PracticeNext"];
export type RetrievalResult = S["RetrievalResult"];

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

async function token(): Promise<string | null> {
  if (!supabase) return null;
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}

type Opts = { method?: "GET" | "POST" | "DELETE"; json?: unknown; form?: FormData };

export async function api<T>(path: string, opts: Opts = {}): Promise<T> {
  const t = await token();
  if (!t) throw new ApiError(401, "unauthenticated", "Sign in to use this page.");
  const headers: Record<string, string> = { Authorization: `Bearer ${t}` };
  if (opts.json !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`${env.apiBaseUrl}${path}`, {
    method: opts.method ?? "GET",
    headers,
    body: opts.form ?? (opts.json !== undefined ? JSON.stringify(opts.json) : undefined),
  });
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const d = body?.error ?? body?.detail;
    const code = typeof d === "object" && d?.code ? d.code : `http_${res.status}`;
    const msg = typeof d === "object" && d?.message ? d.message : typeof d === "string" ? d : res.statusText;
    throw new ApiError(res.status, code, msg || "Request failed");
  }
  return body as T;
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 429) return "Too many requests. Wait a moment and try again.";
    if (e.code === "llm_unavailable" || e.code === "llm_output_invalid")
      return `${e.message} You can retry.`;
    return e.message;
  }
  return "Something went wrong. Check your connection and try again.";
}

export const COURSE_ID = "llm";
