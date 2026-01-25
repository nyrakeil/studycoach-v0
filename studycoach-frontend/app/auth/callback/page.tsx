"use client";

import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabaseClient";

export default function AuthCallback() {
  const [msg, setMsg] = useState("Finishing sign-in…");

  useEffect(() => {
    (async () => {
      // If supabase isn't ready, just continue (demo mode might be active)
      if (!supabase) {
        setMsg("Continuing…");
        window.location.href = "/diagnose";
        return;
      }

      const url = new URL(window.location.href);
      const code = url.searchParams.get("code");

      if (code) {
        const { error } = await supabase.auth.exchangeCodeForSession(code);
        if (error) {
          setMsg(`Auth error: ${error.message}`);
          return;
        }
      }

      setMsg("Signed in. Redirecting…");
      window.location.href = "/diagnose";
    })();
  }, []);

  return (
    <div className="min-h-screen flex items-center justify-center text-sm text-zinc-300">
      {msg}
    </div>
  );
}
