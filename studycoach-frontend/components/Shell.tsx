"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { LogOut, Sparkles } from "lucide-react";
import { supabase } from "@/lib/supabaseClient";

import { clearLegacyDemoId } from "@/lib/auth";

function NavLink({ href, label }: { href: string; label: string }) {
  const pathname = usePathname();
  const active = pathname === href;

  return (
    <Link
      href={href}
      className={[
        "px-4 py-2 rounded-2xl text-sm transition",
        active
          ? "bg-zinc-50 text-zinc-950 shadow-[0_10px_30px_rgba(255,255,255,0.08)]"
          : "text-zinc-300 hover:text-zinc-50 hover:bg-zinc-900/60",
      ].join(" ")}
    >
      {label}
    </Link>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen">
      {/* Top glow line */}
      <div className="h-[1px] w-full bg-gradient-to-r from-transparent via-zinc-500/40 to-transparent" />

      <header className="sticky top-0 z-30 border-b border-zinc-900 bg-zinc-950/70 backdrop-blur">
        <div className="mx-auto max-w-6xl px-4 py-3 flex items-center justify-between">
          <Link href="/learn" className="flex items-center gap-3">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-2xl bg-zinc-900/70 border border-zinc-800/80 shadow-[inset_0_1px_0_rgba(255,255,255,0.05)]">
              <Sparkles className="h-4 w-4" />
            </span>
            <div className="leading-tight">
              <div className="text-sm font-semibold tracking-tight">Study Coach</div>
              <div className="text-xs text-zinc-400">Founder-grade diagnosis</div>
            </div>
          </Link>

          <nav className="hidden md:flex items-center gap-2 rounded-2xl border border-zinc-900 bg-zinc-950/50 p-1">
            <NavLink href="/learn" label="Learn" />
            <NavLink href="/diagnose" label="Diagnose (v0)" />
            <NavLink href="/patterns" label="Patterns" />
            <NavLink href="/drill" label="Drill" />
            <NavLink href="/profile" label="Profile" />
            <NavLink href="/inspector" label="Inspector" />
            {/* --- learning engine nav (B) --- */}
            <NavLink href="/knowledge" label="Knowledge" />
            <NavLink href="/study" label="Study" />
            <NavLink href="/practice" label="Practice" />
            {/* --- end learning engine nav (B) --- */}
          </nav>

          <button
            onClick={async () => {
              clearLegacyDemoId();
              if (supabase) await supabase.auth.signOut();
              window.location.href = "/login";
            }}
            className="inline-flex items-center gap-2 rounded-2xl border border-zinc-800/80 bg-zinc-950/50 px-3 py-2 text-sm text-zinc-100 hover:bg-zinc-900/60 transition"
          >
            <LogOut className="h-4 w-4" />
            Sign out
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-10">{children}</main>

      <footer className="mx-auto max-w-6xl px-4 pb-10 text-xs text-zinc-500">
        Built for hackathon demos • Orchestrator audit on • Dark minimal
      </footer>
    </div>
  );
}
