"use client";

import { useEffect, useMemo, useState } from "react";
import { supabase } from "@/lib/supabaseClient";
import { clearLegacyDemoId, signInWithPassword } from "@/lib/auth";
import { Card, Button, Input, Pill } from "@/components/UI";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [cooldownSec, setCooldownSec] = useState<number>(0);

  const canSend = useMemo(() => {
    return Boolean(email.trim()) && cooldownSec <= 0;
  }, [email, cooldownSec]);

  useEffect(() => {
    // Already signed in -> go straight to /diagnose. Old random demo IDs are discarded (A-014).
    (async () => {
      clearLegacyDemoId();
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
          "Email rate limit exceeded (Supabase). Use password sign-in, or wait ~1 minute and try again."
        );
        return;
      }

      setErr(error.message);
      return;
    }

    setSent(true);
  }

  async function passwordSignIn() {
    setErr(null);
    setSent(false);
    if (!email.trim() || !password) return;
    setBusy(true);
    const error = await signInWithPassword(email, password);
    setBusy(false);
    if (error) {
      setErr(error);
      return;
    }
    window.location.href = "/diagnose";
  }

  return (
    <div className="min-h-screen flex items-center justify-center px-4">
      <div className="w-full max-w-lg space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-2xl font-semibold">Study Coach</div>
            <div className="mt-1 text-sm text-zinc-400">
              Sign in with your account, or get a magic link.
            </div>
          </div>
          <Pill>Dark • Minimal • Demo-ready</Pill>
        </div>

        <Card title="Login" subtitle="Password sign-in (demo account) or an email magic link.">
          <div className="space-y-4">
            <Input
              value={email}
              onChange={setEmail}
              placeholder="you@college.edu"
              type="email"
            />

            <Input
              value={password}
              onChange={setPassword}
              placeholder="Password"
              type="password"
            />

            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
              <Button onClick={passwordSignIn} disabled={busy || !email.trim() || !password}>
                {busy ? "Signing in…" : "Sign in"}
              </Button>

              <Button variant="ghost" onClick={sendLink} disabled={!canSend}>
                {cooldownSec > 0 ? `Wait ${cooldownSec}s` : "Send magic link instead"}
              </Button>
            </div>

            {sent && (
              <div className="text-sm text-zinc-300">Link sent. Check inbox.</div>
            )}

            {err && <div className="text-sm text-red-400">{err}</div>}

            <div className="text-xs text-zinc-500">
              Demo: use the shared demo account (password sign-in avoids email rate limits).
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
