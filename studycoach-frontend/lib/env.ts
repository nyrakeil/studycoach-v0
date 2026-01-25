// studycoach-frontend/lib/env.ts

function s(v: string | undefined): string {
  return (v ?? "").trim();
}

function b(v: string | undefined): boolean {
  return ["1", "true", "yes", "on"].includes((v ?? "").trim().toLowerCase());
}

export const env = {
  supabaseUrl: s(process.env.NEXT_PUBLIC_SUPABASE_URL),
  supabaseAnonKey: s(process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY),
  apiBaseUrl: s(process.env.NEXT_PUBLIC_API_BASE_URL) || "http://127.0.0.1:8000",

  // ✅ Demo Mode (bypass OTP when Supabase rate-limits you)
  demoMode: b(process.env.NEXT_PUBLIC_DEMO_MODE),
  demoUserId: s(process.env.NEXT_PUBLIC_DEMO_USER_ID) || "demo-user",
};

export function envOk() {
  return Boolean(env.supabaseUrl.startsWith("http") && env.supabaseAnonKey.length > 20);
}
