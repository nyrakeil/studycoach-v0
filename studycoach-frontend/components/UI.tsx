"use client";

import { ChevronDown } from "lucide-react";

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
    <div
      className={[
        "rounded-3xl border border-zinc-900/70",
        "bg-zinc-950/70 backdrop-blur",
        "shadow-[0_0_0_1px_rgba(255,255,255,0.04),0_30px_100px_rgba(0,0,0,0.65)]",
        "transition-transform duration-200",
        "hover:-translate-y-[1px]",
      ].join(" ")}
    >
      {(title || subtitle || right) && (
        <div className="flex items-start justify-between gap-4 px-6 pt-6">
          <div>
            {title && <div className="text-base font-semibold tracking-tight">{title}</div>}
            {subtitle && <div className="mt-1 text-sm text-zinc-400 leading-relaxed">{subtitle}</div>}
          </div>
          {right}
        </div>
      )}

      <div className="px-6 pb-6 pt-5">{children}</div>
    </div>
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
      ? "border-emerald-900/60 bg-emerald-950/30 text-emerald-200"
      : tone === "bad"
      ? "border-rose-900/60 bg-rose-950/30 text-rose-200"
      : "border-zinc-800/80 bg-zinc-900/60 text-zinc-200";

  return (
    <span
      className={[
        "inline-flex items-center rounded-full border px-3 py-1 text-xs",
        "shadow-[inset_0_1px_0_rgba(255,255,255,0.05)]",
        toneClass,
      ].join(" ")}
    >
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
    "inline-flex items-center justify-center rounded-2xl px-4 py-3 text-sm font-medium transition active:scale-[0.99]";

  const styles =
    variant === "primary"
      ? [
          "bg-zinc-50 text-zinc-950",
          "hover:bg-white",
          "shadow-[0_10px_30px_rgba(255,255,255,0.06)]",
          "disabled:opacity-60 disabled:cursor-not-allowed",
        ].join(" ")
      : [
          "border border-zinc-800/80 bg-zinc-950/50 text-zinc-200",
          "hover:bg-zinc-900/60",
          "disabled:opacity-60 disabled:cursor-not-allowed",
        ].join(" ");

  return (
    <button
      type={type ?? "button"}
      disabled={disabled}
      onClick={onClick}
      className={`${base} ${styles}`}
    >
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
      className={[
        "w-full rounded-2xl border border-zinc-800/80 bg-zinc-950/60",
        "px-4 py-3 text-sm text-zinc-100 placeholder:text-zinc-600",
        "outline-none transition",
        "focus:border-zinc-600 focus:shadow-[0_0_0_3px_rgba(255,255,255,0.06)]",
      ].join(" ")}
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
      className={[
        "w-full rounded-2xl border border-zinc-800/80 bg-zinc-950/60",
        "px-4 py-3 text-sm text-zinc-100 placeholder:text-zinc-600",
        "outline-none transition",
        "focus:border-zinc-600 focus:shadow-[0_0_0_3px_rgba(255,255,255,0.06)]",
      ].join(" ")}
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
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className={[
          "w-full appearance-none rounded-2xl border border-zinc-800/80 bg-zinc-950/60",
          "px-4 py-3 pr-10 text-sm text-zinc-100 outline-none transition",
          "focus:border-zinc-600 focus:shadow-[0_0_0_3px_rgba(255,255,255,0.06)]",
        ].join(" ")}
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
      <ChevronDown className="pointer-events-none absolute right-4 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
    </div>
  );
}
