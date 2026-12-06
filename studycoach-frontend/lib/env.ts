// studycoach-frontend/lib/env.ts

function s(v: string | undefined): string {
  return (v ?? "").trim();
}

export const env = {
  supabaseUrl: s(process.env.NEXT_PUBLIC_SUPABASE_URL),
  supabaseAnonKey: s(process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY),
  apiBaseUrl: s(process.env.NEXT_PUBLIC_API_BASE_URL) || "http://127.0.0.1:8000",
  // Random-UUID demo mode was removed in A-014: use the password demo account instead.
};

export function envOk() {
  return Boolean(env.supabaseUrl.startsWith("http") && env.supabaseAnonKey.length > 20);
}
