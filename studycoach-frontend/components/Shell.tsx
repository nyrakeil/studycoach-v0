"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, LogOut, Sparkles } from "lucide-react";
import { supabase } from "@/lib/supabaseClient";

import { clearLegacyDemoId } from "@/lib/auth";

function NavLink({ href, label }: { href: string; label: string }) {
  const pathname = usePathname();
  const active = pathname === href || pathname.startsWith(href + "/");

  return (
    <Link
      href={href}
      className={[
        "shrink-0 whitespace-nowrap px-3 py-2 rounded-2xl text-sm transition lg:px-4",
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
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-3">
          <Link href="/learn" className="flex items-center gap-3">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-2xl bg-zinc-900/70 border border-zinc-800/80 shadow-[inset_0_1px_0_rgba(255,255,255,0.05)]">
              <Sparkles className="h-4 w-4" />
            </span>
            <div className="leading-tight">
              <div className="text-sm font-semibold tracking-tight">StudyCoach</div>
              <div className="text-xs text-zinc-400">Adaptive tutor for your course</div>
            </div>
          </Link>

          {/* Primary: the v1.0 learning experience. Scrolls horizontally on narrow screens instead of wrapping. */}
          <nav aria-label="Primary"
               className="order-3 flex w-full items-center gap-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden rounded-2xl border border-zinc-900 bg-zinc-950/50 p-1 md:order-none md:w-auto">
            <NavLink href="/learn" label="Learn" />
            {/* --- learning engine nav (B) --- */}
            <NavLink href="/knowledge" label="Knowledge" />
            <NavLink href="/study" label="Study" />
            <NavLink href="/practice" label="Practice" />
            {/* --- end learning engine nav (B) --- */}
            <NavLink href="/profile" label="Profile" />
          </nav>

          <div className="flex items-center gap-2">
            {/* Secondary: execution traces (also linked from each Learn result and Profile attempt). */}
            <Link href="/inspector" title="Execution inspector: how the coach decided"
                  className="inline-flex items-center gap-2 rounded-2xl px-3 py-2 text-sm text-zinc-400 hover:bg-zinc-900/60 hover:text-zinc-100">
              <Activity className="h-4 w-4" />
              <span className="hidden sm:inline">Inspector</span>
            </Link>
            <button
              onClick={async () => {
                clearLegacyDemoId();
                if (supabase) await supabase.auth.signOut();
                window.location.href = "/login";
              }}
              className="inline-flex items-center gap-2 rounded-2xl border border-zinc-800/80 bg-zinc-950/50 px-3 py-2 text-sm text-zinc-100 hover:bg-zinc-900/60 transition"
            >
              <LogOut className="h-4 w-4" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-10">{children}</main>

      <footer className="mx-auto flex max-w-6xl flex-wrap justify-between gap-2 px-4 pb-10 text-xs text-zinc-500">
        <span>StudyCoach 1.0 · answers are grounded in your uploaded course material</span>
        {/* Legacy v0 pages stay available for baseline comparison and regression testing. */}
        <span>
          v0 baseline:{" "}
          <Link href="/diagnose" className="underline underline-offset-2 hover:text-zinc-300">Diagnose</Link> ·{" "}
          <Link href="/patterns" className="underline underline-offset-2 hover:text-zinc-300">Patterns</Link> ·{" "}
          <Link href="/drill" className="underline underline-offset-2 hover:text-zinc-300">Drill</Link>
        </span>
      </footer>
    </div>
  );
}
