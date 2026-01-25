console.log("SUPABASECLIENT FINGERPRINT A - 2026-01-25 10:xx");

import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { env, envOk } from "./env";

export const supabase: SupabaseClient | null = envOk()
  ? createClient(env.supabaseUrl, env.supabaseAnonKey)
  : null;
