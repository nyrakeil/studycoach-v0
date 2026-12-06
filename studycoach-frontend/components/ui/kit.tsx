"use client";

// Owner: A. Design-system pieces added with the 2026-12 redesign. Presentation only:
// every value shown is passed in by the page from an API response.
import { useId, useState, type ReactNode } from "react";
import { AlertCircle, ChevronRight, type LucideIcon } from "lucide-react";

export type Tone = "neutral" | "coach" | "evidence" | "flag" | "ok" | "danger";

const TAG: Record<Tone, string> = {
  neutral: "border-line-strong bg-surface-2 text-ink-2",
  coach: "border-coach-line bg-coach-soft text-coach-hi",
  evidence: "border-evidence-line bg-evidence-soft text-evidence",
  flag: "border-flag-line bg-flag-soft text-flag",
  ok: "border-ok-line bg-ok-soft text-ok",
  danger: "border-danger-line bg-danger-soft text-danger",
};
const BAR: Record<Tone, string> = {
  neutral: "bg-ink-3",
  coach: "bg-coach",
  evidence: "bg-evidence",
  flag: "bg-flag",
  ok: "bg-ok",
  danger: "bg-danger",
};
const TEXT: Record<Tone, string> = {
  neutral: "text-ink-2",
  coach: "text-coach-hi",
  evidence: "text-evidence",
  flag: "text-flag",
  ok: "text-ok",
  danger: "text-danger",
};

export function Tag({ tone = "neutral", icon: Icon, children }: { tone?: Tone; icon?: LucideIcon; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-sm border px-2 py-0.5 text-xs font-medium ${TAG[tone]}`}>
      {Icon && <Icon className="h-3 w-3" aria-hidden />}
      {children}
    </span>
  );
}

/** A 0..1 value as a thin bar. `label` is read by screen readers; the caller prints the number. */
export function Meter({ value, tone = "neutral", label }: { value: number; tone?: Tone; label: string }) {
  const v = Math.max(0, Math.min(1, value));
  return (
    <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(v * 100)}
         className="h-1 w-full overflow-hidden rounded-full bg-surface-3">
      <div className={`h-full rounded-full ${BAR[tone]} transition-[width] duration-500`} style={{ width: `${v * 100}%` }} />
    </div>
  );
}

/** Discrete evidence counter: n filled segments of `of` (e.g. graded answers toward the 3 needed). */
export function Segments({ n, of, tone = "evidence", label }: { n: number; of: number; tone?: Tone; label: string }) {
  return (
    <div className="flex gap-1" role="img" aria-label={label}>
      {Array.from({ length: of }, (_, i) => (
        <span key={i} className={`h-1 w-5 rounded-full ${i < n ? BAR[tone] : "bg-surface-3"}`} />
      ))}
    </div>
  );
}

export function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: Tone }) {
  return (
    <div className="min-w-0">
      <div className="eyebrow">{label}</div>
      <div className={`mt-1 text-xl font-semibold tracking-tight tabular ${tone ? TEXT[tone] : "text-ink"}`}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-ink-3">{hint}</div>}
    </div>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return (
    <div aria-hidden
         className={`animate-shimmer rounded-sm bg-[linear-gradient(90deg,#14141B_0%,#1B1B24_50%,#14141B_100%)] bg-[length:200%_100%] ${className}`} />
  );
}

export function EmptyState({ icon: Icon, title, children, action }: { icon?: LucideIcon; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-2 rounded-lg border border-dashed border-line-strong px-5 py-6">
      {Icon && <Icon className="h-4 w-4 text-ink-3" aria-hidden />}
      <div className="text-base font-medium text-ink">{title}</div>
      {children && <div className="max-w-prose text-sm text-ink-2">{children}</div>}
      {action && <div className="mt-1">{action}</div>}
    </div>
  );
}

export function ErrorNote({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div role="alert" className="flex items-start gap-2.5 rounded-md border border-danger-line bg-danger-soft px-3 py-2.5 text-sm text-ink">
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden />
      <div className="min-w-0 flex-1">{children}</div>
      {action}
    </div>
  );
}

/** Accessible expand/collapse row. */
export function Disclosure({ summary, children, defaultOpen = false }: { summary: ReactNode; children: ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  return (
    <div>
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}
              className="group flex w-full items-start gap-2 rounded-sm text-left">
        <ChevronRight className={`mt-[3px] h-3.5 w-3.5 shrink-0 text-ink-3 transition-transform group-hover:text-ink-2 ${open ? "rotate-90" : ""}`} aria-hidden />
        <span className="min-w-0 flex-1">{summary}</span>
      </button>
      {open && <div id={id} className="animate-fade-in pl-[22px] pt-2">{children}</div>}
    </div>
  );
}
