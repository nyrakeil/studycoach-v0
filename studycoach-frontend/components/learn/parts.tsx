"use client";

// Owner: A. Presentation pieces of the Learn workspace. Every number, label and timing shown here
// comes from an API response (learn, profile, observations, trace); nothing is simulated.
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { ArrowUpRight } from "lucide-react";
import { MathText } from "@/components/MathText";
import { Meter, Segments, Skeleton, Tag, type Tone } from "@/components/ui/kit";
import { fetchJson } from "@/lib/api";
import type { components } from "@/lib/api-types";

type S = components["schemas"];
export type Profile = S["ProfileOut"];
export type TraceDetail = S["TraceDetail"];
type Observation = S["ObservationOut"];

export const pct = (p: number) => `${Math.round(p * 100)}%`;
export const ms = (v: number | null | undefined) =>
  v == null ? "—" : v < 1000 ? `${Math.round(v)} ms` : `${(v / 1000).toFixed(1)} s`;

/** Answers needed before B's mastery rule reports an estimate (app/contracts/mastery.py). */
export const MIN_GRADED = 3;

// The stages of POST /api/v1/learn, in server order. `by` says who decides in that stage.
export const STAGES: { step: string; label: string; by: "code" | "model"; note: string }[] = [
  { step: "retrieve", label: "Retrieve passages", by: "code", note: "Vector search over your uploaded material" },
  { step: "diagnose", label: "Diagnose the answer", by: "model", note: "Proposal, validated against the course taxonomy" },
  { step: "learner_state", label: "Read learner state", by: "code", note: "Earlier occurrences, mastery, prerequisites" },
  { step: "select_intervention", label: "Select intervention", by: "code", note: "Deterministic policy" },
  { step: "validate_citations", label: "Explain and check citations", by: "model", note: "Citations validated against the retrieved passages" },
  { step: "generate_assessment", label: "Write a check question", by: "model", note: "Targets the diagnosed concept" },
  { step: "record_observation", label: "Record observation", by: "code", note: "Only confident, taxonomy-matched diagnoses" },
];
const STAGE = Object.fromEntries(STAGES.map((s) => [s.step, s]));

const DECISION_TONE: Record<string, Tone> = {
  ok: "evidence", grounded: "evidence", partially_grounded: "flag", confirmed: "flag", created: "ok",
  no_error: "ok", failed: "danger", ungrounded: "danger",
};

export function Section({ label, right, children }: { label: string; right?: ReactNode; children: ReactNode }) {
  return (
    <section className="border-t border-line px-5 py-5 first:border-t-0 md:px-7 md:py-6">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="eyebrow">{label}</h2>
        {right}
      </div>
      {children}
    </section>
  );
}

/** One of the three separate quantities in a diagnosis; `source` names where the number comes from. */
export function Signal({ label, source, value, viz, children }: { label: string; source: string; value: ReactNode; viz?: ReactNode; children?: ReactNode }) {
  return (
    <div className="min-w-0 py-3 sm:px-5 sm:py-0 sm:first:pl-0 sm:last:pr-0">
      <div className="flex items-baseline justify-between gap-2">
        <span className="eyebrow">{label}</span>
        <span className="font-mono text-2xs text-ink-3">{source}</span>
      </div>
      <div className="mt-1.5 text-xl font-semibold tracking-tight tabular">{value}</div>
      {viz && <div className="mt-2">{viz}</div>}
      {children && <p className="mt-2 text-xs leading-relaxed text-ink-3">{children}</p>}
    </div>
  );
}

function Elapsed() {
  const [t, setT] = useState(0);
  useEffect(() => {
    const t0 = performance.now();
    const id = setInterval(() => setT(performance.now() - t0), 100);
    return () => clearInterval(id);
  }, []);
  return <span className="font-mono tabular text-ink">{(t / 1000).toFixed(1)} s</span>;
}

/** While the request runs: the stage order and a real elapsed clock. No per-stage progress is shown,
 *  because the server does not report it until the response (and its trace) arrive. */
export function PipelinePending({ withAnswer }: { withAnswer: boolean }) {
  const stages = STAGES.filter((s) => withAnswer || !["diagnose", "record_observation"].includes(s.step));
  return (
    <div role="status" aria-live="polite">
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-2 text-sm text-ink">
          <span className="relative flex h-2 w-2">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-coach opacity-60" />
            <span className="relative inline-flex h-2 w-2 rounded-full bg-coach" />
          </span>
          Working on the server
        </span>
        <Elapsed />
      </div>
      <ol className="mt-4 space-y-2.5">
        {stages.map((s, i) => (
          <li key={s.step} className="flex gap-3">
            <span className="mt-0.5 w-4 shrink-0 text-right font-mono text-2xs text-ink-3">{i + 1}</span>
            <div className="min-w-0">
              <div className="text-sm text-ink-2">{s.label}</div>
              <div className="text-xs text-ink-3">{s.note}</div>
            </div>
          </li>
        ))}
      </ol>
      <p className="mt-4 border-t border-line pt-3 text-xs leading-relaxed text-ink-3">
        These stages run in this order. The server reports no progress while it works; the time each stage took
        appears here from the stored trace when the answer arrives. Usually 10–30 s.
      </p>
    </div>
  );
}

/** After the response: the stages that actually ran, with their recorded decisions and durations. */
export function PipelineTrace({ trace, traceId }: { trace: TraceDetail | null | "unavailable"; traceId: string }) {
  if (trace === null) return <div className="space-y-2.5"><Skeleton className="h-4 w-2/3" /><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-5/6" /></div>;
  if (trace === "unavailable") {
    return <p className="text-sm text-ink-2">The trace could not be loaded. <Link href={`/inspector?trace=${traceId}`} className="text-coach-hi underline-offset-4 hover:underline">Open it in the Inspector</Link>.</p>;
  }
  const steps = [...trace.steps].sort((a, b) => a.seq - b.seq);
  const total = steps.reduce((n, s) => n + (s.duration_ms ?? 0), 0);
  const max = Math.max(1, ...steps.map((s) => s.duration_ms ?? 0));
  return (
    <div>
      <ol className="space-y-3">
        {steps.map((s) => {
          const meta = STAGE[s.step];
          return (
            <li key={s.seq}>
              <div className="flex items-baseline justify-between gap-2">
                <span className="min-w-0 truncate text-sm text-ink">{meta?.label ?? s.step}</span>
                <span className="shrink-0 font-mono text-xs tabular text-ink-2">{ms(s.duration_ms)}</span>
              </div>
              <div className="mt-1.5 flex items-center gap-2">
                <div className="h-1 flex-1 overflow-hidden rounded-full bg-surface-3" aria-hidden>
                  <div className={`h-full rounded-full ${meta?.by === "model" ? "bg-coach" : "bg-evidence"}`}
                       style={{ width: `${Math.max(1.5, ((s.duration_ms ?? 0) / max) * 100)}%` }} />
                </div>
                {s.decision && <Tag tone={DECISION_TONE[s.decision] ?? "neutral"}>{s.decision.replace(/_/g, " ")}</Tag>}
              </div>
            </li>
          );
        })}
      </ol>
      <div className="mt-4 flex items-center justify-between border-t border-line pt-3 text-xs text-ink-3">
        <span className="flex items-center gap-3">
          <span className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-coach" />model</span>
          <span className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-evidence" />code</span>
        </span>
        <span>stages total <span className="font-mono tabular text-ink-2">{ms(total)}</span></span>
      </div>
      <Link href={`/inspector?trace=${traceId}`} className="mt-3 inline-flex items-center gap-1 text-sm text-coach-hi underline-offset-4 hover:underline">
        Full trace in the Inspector <ArrowUpRight className="h-3.5 w-3.5" aria-hidden />
      </Link>
    </div>
  );
}

/** Recorded occurrences of one misconception, oldest first, from the observations endpoint.
 *  Falls back to the count from the learn response if the list cannot be loaded. */
export function Recurrence({ misconceptionId, count }: { misconceptionId: string; count: number }) {
  const [obs, setObs] = useState<Observation[] | null>(null);
  useEffect(() => {
    let live = true;
    fetchJson<Observation[]>(`/api/v1/profile/misconceptions/${encodeURIComponent(misconceptionId)}/observations`)
      .then((o) => live && setObs([...(o ?? [])].sort((a, b) => a.observed_at.localeCompare(b.observed_at))))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [misconceptionId, count]);

  const marks = obs ?? Array.from({ length: count }, () => null);
  const learn = obs?.filter((o) => o.source_type === "attempt").length;
  return (
    <div>
      <div className="flex flex-wrap items-center gap-1.5" role="img"
           aria-label={`${marks.length} recorded occurrence${marks.length === 1 ? "" : "s"} of this misconception`}>
        {marks.map((o, i) => (
          <span key={i}
                title={o ? `${o.source_type === "attempt" ? "Learn answer" : "Wrong check answer"} · ${new Date(o.observed_at).toLocaleString()} · model confidence ${pct(o.confidence)}` : undefined}
                className={`h-2.5 w-2.5 rounded-full ${!o ? "bg-flag" : o.source_type === "attempt" ? "bg-flag" : "border-[1.5px] border-flag"}`} />
        ))}
      </div>
      {obs && (
        <p className="mt-2 text-xs leading-relaxed text-ink-3">
          <span className="mr-1 inline-block h-2 w-2 rounded-full bg-flag align-middle" /> {learn} Learn answer{learn === 1 ? "" : "s"}
          <span className="ml-3 mr-1 inline-block h-2 w-2 rounded-full border-[1.5px] border-flag align-middle" /> {obs.length - (learn ?? 0)} wrong check answer{obs.length - (learn ?? 0) === 1 ? "" : "s"}
          {obs.length > 0 && <> · first {new Date(obs[0].observed_at).toLocaleDateString()}</>}
        </p>
      )}
    </div>
  );
}

/** Side panel: what the learner model held when the page (re)loaded it from GET /api/v1/profile. */
export function LearnerModel({ profile, concept }: { profile: Profile | null | "unavailable"; concept: (id: string) => string }) {
  if (profile === null) return <div className="space-y-2.5"><Skeleton className="h-4 w-3/4" /><Skeleton className="h-4 w-1/2" /></div>;
  if (profile === "unavailable") return <p className="text-sm text-ink-3">The learner model could not be loaded.</p>;
  const mis = [...profile.misconceptions].sort((a, b) => b.count - a.count).slice(0, 4);
  const mastery = profile.mastery.filter((m) => m.n_observations > 0).slice(0, 4);
  if (!mis.length && !mastery.length) {
    return <p className="text-sm leading-relaxed text-ink-2">Nothing recorded yet. The first misconception the coach is confident about, and your first graded check answer, appear here.</p>;
  }
  return (
    <div className="space-y-5">
      {mis.length > 0 && (
        <div>
          <div className="text-xs text-ink-3">Confirmed misconceptions</div>
          <ul className="mt-2 space-y-2.5">
            {mis.map((m) => (
              <li key={m.misconception_id} className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-sm text-ink"><MathText text={m.name} /></div>
                  <div className="truncate text-xs text-ink-3">{concept(m.concept_id)}</div>
                </div>
                <span className="shrink-0 font-mono text-sm tabular text-flag">{m.count}×</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {mastery.length > 0 && (
        <div>
          <div className="text-xs text-ink-3">Estimated mastery</div>
          <ul className="mt-2 space-y-3">
            {mastery.map((m) => (
              <li key={m.concept_id}>
                <div className="flex items-baseline justify-between gap-3">
                  <span className="min-w-0 truncate text-sm text-ink">{concept(m.concept_id)}</span>
                  <span className="shrink-0 font-mono text-xs tabular text-ink-2">
                    {m.state === "insufficient_evidence" ? `${m.n_observations}/${MIN_GRADED} answers` : pct(m.p_mastery)}
                  </span>
                </div>
                <div className="mt-1.5">
                  {m.state === "insufficient_evidence"
                    ? <Segments n={m.n_observations} of={MIN_GRADED} label={`${m.n_observations} of ${MIN_GRADED} graded answers`} />
                    : <Meter value={m.p_mastery} tone={m.state === "mastered" ? "ok" : "coach"} label={`Estimated mastery of ${concept(m.concept_id)}`} />}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
      <Link href="/profile" className="inline-flex items-center gap-1 text-sm text-coach-hi underline-offset-4 hover:underline">
        Open the learner model <ArrowUpRight className="h-3.5 w-3.5" aria-hidden />
      </Link>
    </div>
  );
}
