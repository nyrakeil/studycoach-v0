"use client";

// Owner: A (P), B (S). Application shell: collapsible sidebar + contextual workspace header.
// Routes are unchanged; B's entries (Knowledge, Study, Practice) are marked below.
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, useSyncExternalStore, type ReactNode } from "react";
import {
  Activity, BookOpen, BrainCircuit, GraduationCap, History, Library, LogOut, Menu, PanelLeftClose, PanelLeftOpen,
  Target, X, type LucideIcon,
} from "lucide-react";
import { supabase } from "@/lib/supabaseClient";
import { clearLegacyDemoId } from "@/lib/auth";

type Item = { href: string; label: string; icon: LucideIcon; hint: string };

const GROUPS: { title: string; items: Item[] }[] = [
  {
    title: "Workspace",
    items: [
      { href: "/learn", label: "Learn", icon: GraduationCap, hint: "Ask, answer, get a grounded diagnosis" },
      // --- learning engine nav (B) ---
      { href: "/study", label: "Study", icon: BookOpen, hint: "Course concepts and prerequisites" },
      { href: "/practice", label: "Practice", icon: Target, hint: "Check questions on your weak spots" },
      // --- end learning engine nav (B) ---
    ],
  },
  {
    title: "Intelligence",
    items: [
      { href: "/profile", label: "Learner Model", icon: BrainCircuit, hint: "What the coach knows about your understanding" },
      // --- learning engine nav (B) ---
      { href: "/knowledge", label: "Knowledge", icon: Library, hint: "Your uploaded course material" },
      // --- end learning engine nav (B) ---
      { href: "/inspector", label: "Inspector", icon: Activity, hint: "How each answer was produced" },
    ],
  },
];

// v0 pages stay reachable for baseline comparison and regression testing.
const LEGACY: Item[] = [
  { href: "/diagnose", label: "Diagnose", icon: History, hint: "v0 baseline" },
  { href: "/patterns", label: "Patterns", icon: History, hint: "v0 baseline" },
  { href: "/drill", label: "Drill", icon: History, hint: "v0 baseline" },
];

const TITLES: Record<string, { title: string; blurb: string }> = Object.fromEntries(
  [...GROUPS.flatMap((g) => g.items), ...LEGACY].map((i) => [i.href, { title: i.label, blurb: i.hint }]),
);

function Mark() {
  // Two linked nodes inside a frame: a learner model, not a sparkle.
  return (
    <svg width="28" height="28" viewBox="0 0 28 28" fill="none" aria-hidden>
      <rect x="0.5" y="0.5" width="27" height="27" rx="7.5" fill="#14141B" stroke="rgba(139,92,246,0.45)" />
      <path d="M9 18.5 14 9.5l5 9" stroke="#A78BFA" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="14" cy="9.5" r="2" fill="#8B5CF6" />
      <circle cx="9" cy="18.5" r="2" fill="#14141B" stroke="#5CC8D7" strokeWidth="1.5" />
      <circle cx="19" cy="18.5" r="2" fill="#14141B" stroke="#A78BFA" strokeWidth="1.5" />
    </svg>
  );
}

function NavItem({ item, collapsed, onNavigate }: { item: Item; collapsed: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const active = pathname === item.href || pathname.startsWith(item.href + "/");
  const Icon = item.icon;
  return (
    <Link
      href={item.href}
      onClick={onNavigate}
      title={collapsed ? item.label : undefined}
      aria-current={active ? "page" : undefined}
      className={[
        "group relative flex h-8 items-center gap-2.5 rounded-md px-2 text-base transition",
        active ? "bg-surface-3 text-ink" : "text-ink-2 hover:bg-surface-2 hover:text-ink",
        collapsed ? "justify-center" : "",
      ].join(" ")}
    >
      {active && <span className="absolute -left-2 top-1.5 h-5 w-0.5 rounded-full bg-coach" aria-hidden />}
      <Icon className={`h-4 w-4 shrink-0 ${active ? "text-coach-hi" : "text-ink-3 group-hover:text-ink-2"}`} aria-hidden />
      {!collapsed && <span className="truncate">{item.label}</span>}
    </Link>
  );
}

function SidebarBody({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  const [email, setEmail] = useState<string | null>(null);
  useEffect(() => {
    supabase?.auth.getSession().then(({ data }) => setEmail(data.session?.user.email ?? null));
  }, []);

  async function signOut() {
    clearLegacyDemoId();
    if (supabase) await supabase.auth.signOut();
    window.location.href = "/login";
  }

  return (
    <div className="flex h-full flex-col">
      <Link href="/learn" onClick={onNavigate} className={`flex h-14 items-center gap-2.5 px-4 ${collapsed ? "justify-center px-0" : ""}`}>
        <Mark />
        {!collapsed && <span className="text-lg font-semibold tracking-tight">StudyCoach</span>}
      </Link>

      <nav aria-label="Primary" className="flex-1 space-y-5 overflow-y-auto px-3 pt-2">
        {GROUPS.map((g) => (
          <div key={g.title}>
            {!collapsed ? <div className="eyebrow px-2 pb-1.5">{g.title}</div> : <div className="mx-2 mb-2 border-t border-line" />}
            <div className="space-y-0.5">
              {g.items.map((i) => <NavItem key={i.href} item={i} collapsed={collapsed} onNavigate={onNavigate} />)}
            </div>
          </div>
        ))}
      </nav>

      <div className="space-y-3 border-t border-line px-3 py-3">
        {!collapsed && (
          <details className="group">
            <summary className="eyebrow flex cursor-pointer list-none items-center justify-between rounded-sm px-2 py-1 hover:text-ink-2">
              v0 baseline
              <span className="text-ink-3 transition group-open:rotate-90">›</span>
            </summary>
            <div className="mt-1 space-y-0.5">
              {LEGACY.map((i) => <NavItem key={i.href} item={i} collapsed={false} onNavigate={onNavigate} />)}
            </div>
          </details>
        )}
        <div className={`flex items-center gap-2 ${collapsed ? "justify-center" : "px-2"}`}>
          {!collapsed && (
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm text-ink" title={email ?? undefined}>{email ?? "Signed in"}</div>
              <div className="text-xs text-ink-3">Student</div>
            </div>
          )}
          <button onClick={signOut} title="Sign out" aria-label="Sign out"
                  className="inline-flex h-8 w-8 items-center justify-center rounded-md text-ink-3 transition hover:bg-surface-2 hover:text-ink">
            <LogOut className="h-4 w-4" aria-hidden />
          </button>
        </div>
      </div>
    </div>
  );
}

const STORE = "sc_sidebar_collapsed";
const listeners = new Set<() => void>();
const sidebarStore = {
  subscribe(fn: () => void) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  },
  get(): boolean {
    try {
      return localStorage.getItem(STORE) === "1";
    } catch {
      return false; // storage unavailable: expanded
    }
  },
  toggle() {
    try {
      localStorage.setItem(STORE, sidebarStore.get() ? "0" : "1");
    } catch {
      // ignore
    }
    listeners.forEach((fn) => fn());
  },
};

export function Shell({ children, actions }: { children: ReactNode; actions?: ReactNode }) {
  const pathname = usePathname();
  const collapsed = useSyncExternalStore(sidebarStore.subscribe, sidebarStore.get, () => false);
  const [drawer, setDrawer] = useState(false);
  const toggle = sidebarStore.toggle;

  const page = TITLES[pathname] ?? { title: "StudyCoach", blurb: "" };
  const legacy = LEGACY.some((l) => l.href === pathname);

  return (
    <div className="flex min-h-screen">
      {/* Desktop sidebar */}
      <aside className={`sticky top-0 hidden h-screen shrink-0 border-r border-line bg-surface-1 transition-[width] duration-200 md:block ${collapsed ? "w-14" : "w-56"}`}>
        <SidebarBody collapsed={collapsed} />
      </aside>

      {/* Mobile drawer */}
      {drawer && (
        <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button className="absolute inset-0 bg-black/60" aria-label="Close navigation" onClick={() => setDrawer(false)} />
          <aside className="absolute inset-y-0 left-0 w-64 animate-fade-in border-r border-line bg-surface-1">
            <SidebarBody collapsed={false} onNavigate={() => setDrawer(false)} />
            <button onClick={() => setDrawer(false)} aria-label="Close navigation"
                    className="absolute right-2 top-3 inline-flex h-8 w-8 items-center justify-center rounded-md text-ink-3 hover:bg-surface-2 hover:text-ink">
              <X className="h-4 w-4" aria-hidden />
            </button>
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-canvas/85 px-4 backdrop-blur md:px-6">
          <button onClick={() => setDrawer(true)} aria-label="Open navigation"
                  className="inline-flex h-8 w-8 items-center justify-center rounded-md text-ink-2 hover:bg-surface-2 hover:text-ink md:hidden">
            <Menu className="h-4 w-4" aria-hidden />
          </button>
          <button onClick={toggle} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-pressed={collapsed}
                  className="hidden h-8 w-8 items-center justify-center rounded-md text-ink-3 transition hover:bg-surface-2 hover:text-ink md:inline-flex">
            {collapsed ? <PanelLeftOpen className="h-4 w-4" aria-hidden /> : <PanelLeftClose className="h-4 w-4" aria-hidden />}
          </button>
          <div className="flex min-w-0 items-baseline gap-3">
            <h1 className="truncate text-lg font-semibold tracking-tight">{page.title}</h1>
            {page.blurb && <span className="hidden truncate text-sm text-ink-3 lg:inline">{page.blurb}</span>}
          </div>
          <div className="ml-auto flex items-center gap-2">
            {legacy && <span className="rounded-sm border border-line-strong px-2 py-0.5 text-xs text-ink-3">v0 baseline</span>}
            {actions}
            <span className="hidden items-center gap-1.5 rounded-sm border border-line px-2 py-1 text-xs text-ink-2 sm:inline-flex">
              <span className="h-1.5 w-1.5 rounded-full bg-evidence" aria-hidden />
              Introduction to LLMs
            </span>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1180px] flex-1 px-4 py-6 md:px-6 md:py-8">{children}</main>
      </div>
    </div>
  );
}
