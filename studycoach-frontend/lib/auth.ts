// studycoach-frontend/lib/auth.ts (owner A, A-014)
// Identity comes only from the Supabase session. The backend verifies the
// access token (ES256 via JWKS); the frontend never invents user IDs.
import { supabase } from "./supabaseClient";

const LEGACY_DEMO_KEY = "sc_demo_user_id"; // v0 random-UUID demo mode (removed)

export function clearLegacyDemoId(): void {
  try {
    localStorage.removeItem(LEGACY_DEMO_KEY);
  } catch {
    // storage unavailable: nothing to clear
  }
}

export async function getAccessToken(): Promise<string | null> {
  if (!supabase) return null;
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}

export async function getSessionUserId(): Promise<string | null> {
  if (!supabase) return null;
  const { data } = await supabase.auth.getSession();
  return data.session?.user.id ?? null;
}

export async function signInWithPassword(email: string, password: string): Promise<string | null> {
  if (!supabase) return "Authentication service unavailable.";
  const { error } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
  return error ? error.message : null;
}

export async function signOut(): Promise<void> {
  clearLegacyDemoId();
  if (supabase) await supabase.auth.signOut();
}

export function redirectToLogin(): void {
  if (typeof window !== "undefined" && window.location.pathname !== "/login") {
    window.location.href = "/login";
  }
}
