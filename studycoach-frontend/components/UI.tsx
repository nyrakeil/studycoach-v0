"use client";

// Owner: A (P), B (S). Shared primitives. Exports and props are stable (B's pages use them);
// the 2026-12 redesign only changed their styling (design tokens in tailwind.config.js).
import { ChevronDown } from "lucide-react";

const FIELD =
  "w-full rounded-md border border-line bg-surface-2 px-3 py-2.5 text-base text-ink placeholder:text-ink-3 " +
  "outline-none transition hover:border-line-strong focus:border-coach-line focus:shadow-focus";

export function Card({
  title,
  subtitle,
  children,
  right,
}: {
  title?: string;
  subtitle?: string;
  children: React.ReactNode;
  right?: React.ReactNode;
}) {
  return (
    <section className="rounded-lg border border-line bg-surface-1">
      {(title || subtitle || right) && (
        <header className="flex items-start justify-between gap-4 border-b border-line px-5 py-3.5">
          <div className="min-w-0">
            {title && <h2 className="text-base font-semibold tracking-tight text-ink">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-sm text-ink-2">{subtitle}</p>}
          </div>
          {right && <div className="shrink-0">{right}</div>}
        </header>
      )}
      <div className="px-5 py-4">{children}</div>
    </section>
  );
}

export function Pill({
  children,
  tone = "default",
}: {
  children: React.ReactNode;
  tone?: "default" | "good" | "bad";
}) {
  const toneClass =
    tone === "good"
      ? "border-ok-line bg-ok-soft text-ok"
      : tone === "bad"
      ? "border-danger-line bg-danger-soft text-danger"
      : "border-line-strong bg-surface-2 text-ink-2";

  return (
    <span className={`inline-flex items-center whitespace-nowrap rounded-sm border px-2 py-0.5 text-xs font-medium ${toneClass}`}>
      {children}
    </span>
  );
}

export function Button({
  children,
  onClick,
  type,
  disabled,
  variant = "primary",
}: {
  children: React.ReactNode;
  onClick?: () => void;
  type?: "button" | "submit";
  disabled?: boolean;
  variant?: "primary" | "ghost";
}) {
  const base =
    "inline-flex h-9 items-center justify-center gap-2 rounded-md px-3.5 text-base font-medium transition " +
    "active:translate-y-px disabled:cursor-not-allowed disabled:opacity-50 disabled:active:translate-y-0";

  const styles =
    variant === "primary"
      ? "bg-coach text-white shadow-[0_1px_0_rgba(255,255,255,0.18)_inset] hover:bg-coach-hi"
      : "border border-line-strong bg-transparent text-ink hover:bg-surface-2";

  return (
    <button type={type ?? "button"} disabled={disabled} onClick={onClick} className={`${base} ${styles}`}>
      {children}
    </button>
  );
}

export function Input({
  value,
  onChange,
  placeholder,
  type = "text",
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  type?: string;
}) {
  return (
    <input
      type={type}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      className={FIELD}
    />
  );
}

export function TextArea({
  value,
  onChange,
  placeholder,
  rows = 5,
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  rows?: number;
}) {
  return (
    <textarea
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      rows={rows}
      className={`${FIELD} resize-y leading-relaxed`}
    />
  );
}

export function Select({
  value,
  onChange,
  options,
}: {
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <div className="relative">
      <select value={value} onChange={(e) => onChange(e.target.value)} className={`${FIELD} appearance-none pr-9`}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
      <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-3" />
    </div>
  );
}
