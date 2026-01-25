"use client";

import { useEffect, useMemo, useState } from "react";
import { supabase } from "@/lib/supabaseClient";
import { Card, Button, Input, Pill } from "@/components/UI";

const DEMO_KEY = "sc_demo_user_id";

// UUID validator (backend requires this exact shape)
function isUuid(v: string | null): v is string {
  if (!v) return false;
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(
    v.trim()
  );
}

function getDemoUserId(): string | null {
  try {
    const raw = localStorage.getItem(DEMO_KEY);
    return isUuid(raw) ? raw.trim() : null;
  } catch {
    return null;
  }
}

function setDemoUserId(id: string) {
  try {
    localStorage.setItem(DEMO_KEY, id);
  } catch {}
}

function clearDemoUserId() {
  try {
    localStorage.removeItem(DEMO_KEY);
  } catch {}
}

function makeUuid(): string {
  // Best: real UUID
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  // Fallback: stable valid UUID (still passes backend)
  // (Not ideal for uniqueness, but perfect for demos)
  return "00000000-0000-0000-0000-000000000001";
}

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [cooldownSec, setCooldownSec] = useState<number>(0);

  const canSend = useMemo(() => {
    return Boolean(email.trim()) && cooldownSec <= 0;
  }, [email, cooldownSec]);

  useEffect(() => {
    // If already authenticated OR demo-mode active -> go straight to /diagnose
    (async () => {
      const demo = getDemoUserId();
      if (demo) {
        window.location.href = "/diagnose";
        return;
      }

      if (supabase) {
        const { data } = await supabase.auth.getSession();
        if (data.session) window.location.href = "/diagnose";
      }
    })();
  }, []);

  useEffect(() => {
    if (cooldownSec <= 0) return;
    const t = setInterval(() => {
      setCooldownSec((s) => Math.max(0, s - 1));
    }, 1000);
    return () => clearInterval(t);
  }, [cooldownSec]);

  async function sendLink() {
    setErr(null);
    setSent(false);

    if (!email.trim()) return;

    if (!supabase) {
      setErr("Authentication service unavailable (supabase client not ready).");
      return;
    }

    const redirectTo =
      typeof window !== "undefined"
        ? `${window.location.origin}/auth/callback`
        : undefined;

    const { error } = await supabase.auth.signInWithOtp({
      email: email.trim(),
      options: { emailRedirectTo: redirectTo },
    });

    if (error) {
      const anyErr: any = error;
      const status = anyErr?.status;

      if (status === 429 || String(error.message).toLowerCase().includes("rate")) {
        setCooldownSec(60);
        setErr(
          "Email rate limit exceeded (Supabase). Use Demo Mode for now, or wait ~1 minute and try again."
        );
        return;
      }

      setErr(error.message);
      return;
    }

    setSent(true);
  }

  function useDemoMode() {
    setErr(null);
    setSent(false);

    // IMPORTANT: must be a pure UUID (no prefix), or backend rejects it.
    const id = makeUuid();

    clearDemoUserId();
    setDemoUserId(id);

    window.location.href = "/diagnose";
  }

  return (
    <div className="min-h-screen flex items-center justify-center px-4">
      <div className="w-full max-w-lg space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-2xl font-semibold">Study Coach</div>
            <div className="mt-1 text-sm text-zinc-400">
              Magic-link login. No passwords. Ship fast.
            </div>
          </div>
          <Pill>Dark • Minimal • Demo-ready</Pill>
        </div>

        <Card title="Login" subtitle="Get a sign-in link in your email (or use Demo Mode).">
          <div className="space-y-4">
            <Input
              value={email}
              onChange={setEmail}
              placeholder="you@college.edu"
              type="email"
            />

            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
              <Button onClick={sendLink} disabled={!canSend}>
                {cooldownSec > 0 ? `Wait ${cooldownSec}s` : "Send magic link"}
              </Button>

              <Button variant="ghost" onClick={useDemoMode}>
                Use Demo Mode
              </Button>
            </div>

            {sent && (
              <div className="text-sm text-zinc-300">Link sent. Check inbox.</div>
            )}

            {err && <div className="text-sm text-red-400">{err}</div>}

            <div className="text-xs text-zinc-500">
              Tip: For hackathon demos, Demo Mode is safer than OTP rate limits.
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
