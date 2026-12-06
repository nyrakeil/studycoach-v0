"use client";

// A-033: execution inspector. Lists the signed-in user's own traces (GET /api/v1/traces) and shows
// the recorded steps of one (GET /api/v1/traces/{id}): what ran, who decided (model or code), the
// decision and how long it took. Step data is sanitised server-side (no prompts or student text, D-030).
// Nothing is computed here beyond sums and proportions of the recorded durations.
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Bot, Braces, Code2 } from "lucide-react";
import { Shell } from "@/components/Shell";
import { MathText } from "@/components/MathText";
import { Disclosure, EmptyState, ErrorNote, Skeleton, Tag, type Tone } from "@/components/ui/kit";
import { STAGES, ms, pct } from "@/components/learn/parts";
import { ApiError, fetchJson } from "@/lib/api";
import { getSessionUserId, redirectToLogin } from "@/lib/auth";
import { humanize, useCourseNames } from "@/lib/courseNames";
import type { components } from "@/lib/api-types";

type TraceSummary = components["schemas"]["TraceSummary"];
type TraceDetail = components["schemas"]["TraceDetail"];
type TraceStep = components["schemas"]["TraceStep"];

const COURSE_ID = "llm"; // only used to print concept names next to their IDs

const STATUS: Record<string, { label: string; tone: Tone; dot: string }> = {
  completed: { label: "Completed", tone: "ok", dot: "bg-ok" },
  ungrounded: { label: "Ungrounded", tone: "flag", dot: "bg-flag" },
  clarify: { label: "Asked to clarify", tone: "neutral", dot: "bg-ink-3" },
  failed: { label: "Failed", tone: "danger", dot: "bg-danger" },
};
const INCOMPLETE = { label: "Incomplete", tone: "neutral" as Tone, dot: "bg-ink-3" };

const DECISION_TONE: Record<string, Tone> = {
  ok: "evidence", grounded: "evidence", partially_grounded: "flag", confirmed: "flag", created: "ok",
  no_error: "ok", failed: "danger", ungrounded: "danger", skipped: "neutral",
};

const STAGE = Object.fromEntries(STAGES.map((s) => [s.step, s]));
// "explain" is only recorded when the explanation call itself fails.
const kindOf = (step: string): "model" | "code" | null => (step === "explain" ? "model" : STAGE[step]?.by ?? null);

// Readable names for the recorded step fields. Unknown fields fall back to their key.
const FIELD: Record<string, string> = {
  chunk_count: "Passages retrieved", top_score: "Best similarity (cosine)", sufficient: "Enough evidence to answer",
  concept_id: "Concept", misconception_id: "Misconception", confidence: "Model-reported confidence",
  evidence_chunks: "Passages used as evidence", misconception_count: "Occurrences incl. this one",
  mastery_state: "Mastery state", mastery_p: "BKT value", weak_prerequisites: "Weak prerequisites",
  reason: "Policy reason", valid_citations: "Citations that passed validation", error: "Error kind",
};

function errorText(e: unknown, fallback: string): string {
  if (e instanceof ApiError) return e.requestId ? `${e.message} (request ${e.requestId})` : e.message;
  return fallback;
}

const clock = (iso: string) => new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });

function Kind({ kind }: { kind: "model" | "code" | null }) {
  if (!kind) return null;
  const Icon = kind === "model" ? Bot : Code2;
  return (
    <span className={`inline-flex items-center gap-1 font-mono text-2xs uppercase ${kind === "model" ? "text-coach-hi" : "text-evidence"}`}>
      <Icon className="h-3 w-3" aria-hidden />{kind === "model" ? "LLM" : "code"}
    </span>
  );
}

type Names = { concept: (id: string) => string; misconception: (id: string) => string };

function Value({ k, v, concept, state }: { k: string; v: unknown; concept: Names; state?: unknown }): ReactNode {
  if (v === null || v === undefined) return <span className="text-ink-3">none</span>;
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (k === "confidence" && typeof v === "number") return pct(v);
  if (k === "top_score" && typeof v === "number") return v.toFixed(3);
  if (k === "mastery_p" && typeof v === "number") {
    return <>{v.toFixed(3)}{state === "insufficient_evidence" && <span className="text-ink-3"> · provisional, not an estimate yet</span>}</>;
  }
  if (k === "mastery_state" && typeof v === "string") return v.replace(/_/g, " ");
  if (k === "concept_id" && typeof v === "string") return <>{concept.concept(v)} <span className="font-mono text-xs text-ink-3">{v}</span></>;
  if (k === "misconception_id" && typeof v === "string") return <><MathText text={concept.misconception(v)} /> <span className="break-all font-mono text-xs text-ink-3">{v}</span></>;
  if (Array.isArray(v)) {
    if (v.length === 0) return <span className="text-ink-3">none</span>;
    return v.map((x) => (k === "weak_prerequisites" && typeof x === "string" ? concept.concept(x) : typeof x === "string" ? x : JSON.stringify(x))).join(", ");
  }
  if (typeof v === "object") return <span className="break-all font-mono text-xs">{JSON.stringify(v)}</span>;
  return String(v);
}

function Raw({ value }: { value: unknown }) {
  return (
    <Disclosure summary={<span className="inline-flex items-center gap-1.5 text-xs text-ink-3 group-hover:text-ink-2"><Braces className="h-3 w-3" aria-hidden />Raw JSON</span>}>
      <pre className="overflow-x-auto rounded-md border border-line bg-canvas p-3 font-mono text-xs leading-relaxed text-ink-2">{JSON.stringify(value, null, 2)}</pre>
    </Disclosure>
  );
}

function Step({ s, max, last, learnerState, concept }: { s: TraceStep; max: number; last: boolean; learnerState: TraceStep | undefined; concept: Names }) {
  const kind = kindOf(s.step);
  const meta = STAGE[s.step];
  const entries = Object.entries(s.data ?? {});
  const ls = s.step === "select_intervention" ? learnerState?.data : undefined;
  return (
    <li className="relative flex gap-4 pb-6 last:pb-0">
      {!last && <span className="absolute left-[11px] top-7 h-[calc(100%-1.5rem)] w-px bg-line-strong" aria-hidden />}
      <span className={`relative z-10 mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border font-mono text-2xs tabular ${
        kind === "model" ? "border-coach bg-coach-soft text-coach-hi" : kind === "code" ? "border-evidence-line bg-evidence-soft text-evidence" : "border-line-strong bg-surface-2 text-ink-2"}`}>
        {s.seq}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h3 className="text-md font-semibold tracking-tight">{meta?.label ?? humanize(s.step)}</h3>
          <span className="font-mono text-xs text-ink-3">{s.step}</span>
          <Kind kind={kind} />
          {s.decision && <Tag tone={DECISION_TONE[s.decision] ?? "coach"}>{s.decision.replace(/_/g, " ")}</Tag>}
          <span className="ml-auto font-mono text-sm tabular text-ink">{ms(s.duration_ms)}</span>
        </div>
        <div className="mt-2 h-1 overflow-hidden rounded-full bg-surface-3" aria-hidden>
          <div className={`h-full rounded-full ${kind === "model" ? "bg-coach" : kind === "code" ? "bg-evidence" : "bg-ink-3"}`}
               style={{ width: `${Math.max(0.75, ((s.duration_ms ?? 0) / max) * 100)}%` }} />
        </div>
        {meta && <p className="mt-2 text-sm text-ink-2">{meta.note}</p>}

        {ls && (
          <div className="mt-3 rounded-md border border-coach-line bg-coach-soft px-3.5 py-2.5">
            <div className="eyebrow text-coach-hi">Decided from the learner state read in step {learnerState?.seq}</div>
            <div className="mt-1.5 flex flex-wrap gap-x-6 gap-y-1 text-sm">
              {["misconception_count", "mastery_state", "weak_prerequisites"].filter((k) => k in ls).map((k) => (
                <span key={k}><span className="text-ink-2">{FIELD[k]}: </span><Value k={k} v={ls[k]} concept={concept} /></span>
              ))}
            </div>
          </div>
        )}

        {entries.length > 0 && (
          <>
            <dl className="mt-3 grid gap-x-6 gap-y-2 sm:grid-cols-2">
              {entries.map(([k, v]) => (
                <div key={k} className="min-w-0">
                  <dt className="text-xs text-ink-3">{FIELD[k] ?? humanize(k)}</dt>
                  <dd className="text-sm text-ink"><Value k={k} v={v} concept={concept} state={s.data?.mastery_state} /></dd>
                </div>
              ))}
            </dl>
            <div className="mt-3"><Raw value={s.data} /></div>
          </>
        )}
      </div>
    </li>
  );
}

export default function InspectorPage() {
  const [ready, setReady] = useState(false);
  const [traces, setTraces] = useState<TraceSummary[] | null>(null);
  const [selected, setSelected] = useState<TraceDetail | null>(null);
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const names = useCourseNames(COURSE_ID);

  const open = useCallback(async (id: string) => {
    setErr(null);
    setLoadingId(id);
    try {
      setSelected(await fetchJson<TraceDetail>(`/api/v1/traces/${encodeURIComponent(id)}`));
    } catch (e) {
      setSelected(null);
      setErr(errorText(e, "Failed to load trace"));
    } finally {
      setLoadingId(null);
    }
  }, []);

  useEffect(() => {
    (async () => {
      if (!(await getSessionUserId())) return redirectToLogin();
      setReady(true);
      try {
        const list = (await fetchJson<TraceSummary[]>("/api/v1/traces?limit=50")) ?? [];
        setTraces(list);
        // Deep link from Learn / Learner Model: /inspector?trace=<id>. Otherwise show the latest run.
        const linked = new URLSearchParams(window.location.search).get("trace");
        const first = linked ?? list[0]?.trace_id;
        if (first) open(first);
      } catch (e) {
        setErr(errorText(e, "Failed to load traces"));
      }
    })();
  }, [open]);

  const { loadConcept } = names;
  useEffect(() => {
    // Misconception names come with their concept (existing read-only endpoint); IDs stay visible.
    selected?.steps.forEach((s) => typeof s.data?.concept_id === "string" && loadConcept(s.data.concept_id));
  }, [selected, loadConcept]);

  if (!ready) return null;

  const steps = selected ? [...selected.steps].sort((a, b) => a.seq - b.seq) : [];
  const total = steps.reduce((n, s) => n + (s.duration_ms ?? 0), 0);
  const max = Math.max(1, ...steps.map((s) => s.duration_ms ?? 0));
  const model = steps.filter((s) => kindOf(s.step) === "model").reduce((n, s) => n + (s.duration_ms ?? 0), 0);
  const summary = traces?.find((t) => t.trace_id === selected?.trace_id);
  const st = selected ? STATUS[selected.status ?? ""] ?? INCOMPLETE : INCOMPLETE;
  const learnerState = steps.find((s) => s.step === "learner_state");

  return (
    <Shell>
      <div className="space-y-4">
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="grid gap-6 lg:grid-cols-[280px_minmax(0,1fr)] lg:items-start">
          {/* Run history */}
          <section className="overflow-hidden rounded-lg border border-line bg-surface-1 lg:sticky lg:top-20">
            <header className="flex items-center justify-between border-b border-line px-4 py-3">
              <h2 className="eyebrow">Runs</h2>
              <span className="text-xs text-ink-3">{traces ? `${traces.length} · yours only` : ""}</span>
            </header>
            {traces === null ? (
              err ? <p className="p-4 text-sm text-ink-2">Could not load runs.</p>
                  : <div className="space-y-2 p-4" role="status" aria-label="Loading runs"><Skeleton className="h-8 w-full" /><Skeleton className="h-8 w-full" /></div>
            ) : traces.length === 0 ? (
              <p className="p-4 text-sm leading-relaxed text-ink-2">No runs yet. Submit an answer on the Learn page to create one.</p>
            ) : (
              <ul className="max-h-[70vh] overflow-y-auto py-1">
                {traces.map((t) => {
                  const on = selected?.trace_id === t.trace_id;
                  const s = STATUS[t.status ?? ""] ?? INCOMPLETE;
                  return (
                    <li key={t.trace_id}>
                      <button onClick={() => open(t.trace_id)} aria-current={on ? "true" : undefined}
                              className={`relative flex w-full items-center gap-3 px-4 py-2 text-left transition ${on ? "bg-surface-3" : "hover:bg-surface-2"}`}>
                        {on && <span className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-coach" aria-hidden />}
                        <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${s.dot}`} title={s.label} />
                        <span className="min-w-0 flex-1">
                          <span className="flex items-baseline gap-2">
                            <span className="text-sm font-medium">{t.workflow}</span>
                            <span className="truncate text-xs text-ink-3">{s.label.toLowerCase()}</span>
                          </span>
                          <span className="block font-mono text-xs tabular text-ink-2">{day(t.started_at)} · {clock(t.started_at)}</span>
                        </span>
                        <span className="shrink-0 font-mono text-xs tabular text-ink-2">{loadingId === t.trace_id ? "…" : ms(t.duration_ms)}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          {/* Selected run */}
          {!selected ? (
            loadingId ? <Skeleton className="h-64 w-full" />
              : <EmptyState title="Select a run">Each run is one request. Its steps show what was retrieved, what the model proposed, what the code decided and how long each took.</EmptyState>
          ) : (
            <section className="min-w-0 overflow-hidden rounded-lg border border-line bg-surface-1">
              <header className="border-b border-line px-5 py-4 md:px-6">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                  <h2 className="text-lg font-semibold tracking-tight">{selected.workflow} run</h2>
                  <Tag tone={st.tone}>{st.label}</Tag>
                  <span className="break-all font-mono text-xs text-ink-3">{selected.trace_id}</span>
                </div>
                <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
                  {[
                    ["Started", summary ? `${day(summary.started_at)} · ${clock(summary.started_at)}` : "—"],
                    ["Total duration", ms(summary?.duration_ms)],
                    ["In LLM calls", steps.length ? `${ms(model)}${total ? ` · ${model < total && Math.round((model / total) * 100) === 100 ? "over 99%" : pct(model / total)} of stages` : ""}` : "—"],
                    ["Steps recorded", String(steps.length)],
                  ].map(([k, v]) => (
                    <div key={k}><dt className="eyebrow">{k}</dt><dd className="mt-1 font-mono text-sm tabular">{v}</dd></div>
                  ))}
                </dl>
                {total > 0 && (
                  <div className="mt-4">
                    <div className="flex h-2 gap-px overflow-hidden rounded-full bg-surface-3" role="img" aria-label="Share of the recorded time per step">
                      {steps.map((s) => (
                        <span key={s.seq} title={`${STAGE[s.step]?.label ?? s.step} · ${ms(s.duration_ms)}`}
                              className={kindOf(s.step) === "model" ? "bg-coach" : kindOf(s.step) === "code" ? "bg-evidence" : "bg-ink-3"}
                              style={{ width: `${((s.duration_ms ?? 0) / total) * 100}%` }} />
                      ))}
                    </div>
                    <div className="mt-2 flex items-center gap-4 text-xs text-ink-2">
                      <span className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-coach" />LLM call (output validated by code)</span>
                      <span className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-evidence" />deterministic code</span>
                    </div>
                  </div>
                )}
              </header>

              <div className="px-5 py-6 md:px-6">
                {steps.length === 0 ? (
                  <p className="text-sm text-ink-2">This run recorded no steps.</p>
                ) : (
                  <ol>
                    {steps.map((s, i) => (
                      <Step key={s.seq} s={s} max={max} last={i === steps.length - 1} learnerState={learnerState} concept={names} />
                    ))}
                  </ol>
                )}
              </div>
              <footer className="border-t border-line px-5 py-3.5 md:px-6"><Raw value={selected} /></footer>
            </section>
          )}
        </div>
      </div>
    </Shell>
  );
}
