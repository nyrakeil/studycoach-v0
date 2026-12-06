"use client";

// A-032: learner model. Two kinds of information, kept visibly apart:
//  - observed evidence: recorded misconception occurrences and learn requests (append-only history);
//  - inferred state: concept mastery estimated by B's BKT engine from graded answers.
// Rules: no percentage for "insufficient evidence"; when the mastery engine is unavailable, say so.
// Everything shown comes from GET /api/v1/profile and the per-misconception observations endpoint.
import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, Eye, Sigma } from "lucide-react";
import { Shell } from "@/components/Shell";
import { MathText } from "@/components/MathText";
import { Disclosure, EmptyState, ErrorNote, Segments, Skeleton, Stat, Tag, type Tone } from "@/components/ui/kit";
import { MIN_GRADED, pct } from "@/components/learn/parts";
import { ApiError, fetchJson } from "@/lib/api";
import { getSessionUserId, redirectToLogin } from "@/lib/auth";
import { useCourseNames } from "@/lib/courseNames";
import type { components } from "@/lib/api-types";

type Profile = components["schemas"]["ProfileOut"];
type Mastery = components["schemas"]["MasteryEstimate"];
type Observation = components["schemas"]["ObservationOut"];

const COURSE_ID = "llm"; // demo course; course picker arrives with B's course list
const MASTERED_AT = 0.85; // B's rule (app/contracts/mastery.py): mastered iff p >= 0.85 on 2+ different questions
const EAGER_HISTORIES = 8; // occurrence timelines loaded with the page; the rest load when opened

const ATTEMPT_TONE: Record<string, Tone> = { completed: "ok", failed: "danger", ungrounded: "flag", clarify: "neutral" };

function errorText(e: unknown, fallback: string): string {
  if (e instanceof ApiError) return e.requestId ? `${e.message} (request ${e.requestId})` : e.message;
  return fallback;
}

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

function Kind({ kind }: { kind: "observed" | "inferred" }) {
  return kind === "observed"
    ? <Tag tone="evidence" icon={Eye}>Observed</Tag>
    : <Tag tone="coach" icon={Sigma}>Inferred</Tag>;
}

function Block({ title, kind, note, right, children }: { title: string; kind: "observed" | "inferred"; note: string; right?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-line bg-surface-1">
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 border-b border-line px-5 py-4 md:px-6">
        <div className="min-w-0">
          <div className="flex items-center gap-2.5">
            <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
            <Kind kind={kind} />
          </div>
          <p className="mt-1 max-w-[72ch] text-sm leading-relaxed text-ink-2">{note}</p>
        </div>
        {right}
      </header>
      {children}
    </section>
  );
}

/** Occurrences in recorded order: filled = Learn answer, ring = wrong check answer. */
function Dots({ obs, count }: { obs: Observation[] | undefined; count: number }) {
  const marks: (Observation | null)[] = obs ?? Array.from({ length: count }, () => null);
  return (
    <div className="flex flex-wrap items-center gap-1.5" role="img" aria-label={`${marks.length} recorded occurrence${marks.length === 1 ? "" : "s"}`}>
      {marks.map((o, i) => (
        <span key={i} title={o ? `${o.source_type === "attempt" ? "Learn answer" : "Wrong check answer"} · ${when(o.observed_at)}` : undefined}
              className={`h-2.5 w-2.5 rounded-full ${!o ? "bg-flag/50" : o.source_type === "attempt" ? "bg-flag" : "border-[1.5px] border-flag"}`} />
      ))}
    </div>
  );
}

function MasteryRow({ m, name }: { m: Mastery; name: string }) {
  const established = m.state !== "insufficient_evidence";
  return (
    <li className="grid gap-x-6 gap-y-2 px-5 py-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] md:items-center md:px-6">
      <div className="min-w-0">
        <div className="truncate text-md font-medium">{name}</div>
        <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-2">
          <span className="inline-flex items-center gap-1.5">
            <Segments n={Math.min(m.n_observations, MIN_GRADED)} of={MIN_GRADED} label={`${m.n_observations} graded answers, ${MIN_GRADED} needed for an estimate`} />
            <span className="tabular">{m.n_observations} graded answer{m.n_observations === 1 ? "" : "s"}</span>
          </span>
          <span className="tabular">{m.distinct_items} different question{m.distinct_items === 1 ? "" : "s"}</span>
        </div>
      </div>
      {established ? (
        <div className="flex items-center gap-3">
          <div className="relative h-1.5 flex-1 rounded-full bg-surface-3" role="meter" aria-label={`Estimated mastery of ${name}`}
               aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(m.p_mastery * 100)}>
            <div className={`h-full rounded-full ${m.state === "mastered" ? "bg-ok" : "bg-coach"}`} style={{ width: `${Math.max(1, m.p_mastery * 100)}%` }} />
            <span className="absolute -top-1 h-3.5 w-px bg-ink-3" style={{ left: `${MASTERED_AT * 100}%` }} title={`Mastered from ${pct(MASTERED_AT)}`} aria-hidden />
          </div>
          <span className="w-10 text-right font-mono text-sm tabular">{pct(m.p_mastery)}</span>
          <Tag tone={m.state === "mastered" ? "ok" : "coach"}>{m.state === "mastered" ? "Mastered" : "Learning"}</Tag>
        </div>
      ) : (
        <div className="text-sm text-ink-2">
          Not enough evidence for an estimate
          <span className="text-ink-3"> · {MIN_GRADED - m.n_observations} more graded answer{MIN_GRADED - m.n_observations === 1 ? "" : "s"} needed</span>
        </div>
      )}
    </li>
  );
}

export default function ProfilePage() {
  const [ready, setReady] = useState(false);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [history, setHistory] = useState<Record<string, Observation[]>>({});
  const [err, setErr] = useState<string | null>(null);
  const names = useCourseNames(COURSE_ID);

  useEffect(() => {
    (async () => {
      if (!(await getSessionUserId())) return redirectToLogin();
      setReady(true);
      try {
        setProfile(await fetchJson<Profile>(`/api/v1/profile?course_id=${COURSE_ID}`));
      } catch (e) {
        setErr(errorText(e, "Failed to load the learner model"));
      }
    })();
  }, []);

  const { loadConcept } = names;
  useEffect(() => {
    const ids = new Set<string>();
    profile?.misconceptions.forEach((m) => ids.add(m.concept_id));
    profile?.recent_attempts?.forEach((a) => a.concept_id && ids.add(a.concept_id));
    ids.forEach((id) => loadConcept(id));
  }, [profile, loadConcept]);

  async function loadHistory(id: string) {
    try {
      const rows = await fetchJson<Observation[]>(`/api/v1/profile/misconceptions/${encodeURIComponent(id)}/observations`);
      const sorted = [...(rows ?? [])].sort((a, b) => a.observed_at.localeCompare(b.observed_at));
      setHistory((h) => ({ ...h, [id]: sorted }));
    } catch {
      // The count from the profile is still shown; the timeline is simply not drawn.
    }
  }

  useEffect(() => {
    profile?.misconceptions.slice(0, EAGER_HISTORIES).forEach((m) => loadHistory(m.misconception_id));
  }, [profile]);

  if (!ready) return null;

  const mis = profile ? [...profile.misconceptions].sort((a, b) => b.count - a.count) : [];
  const graded = profile?.mastery.filter((m) => m.n_observations > 0) ?? [];
  const untouched = profile?.mastery.filter((m) => m.n_observations === 0) ?? [];
  const attempts = profile?.recent_attempts ?? [];
  const traceOf = Object.fromEntries(attempts.filter((a) => a.trace_id).map((a) => [a.attempt_id, a.trace_id as string]));

  return (
    <Shell>
      <div className="space-y-6">
        {err && <ErrorNote>{err}</ErrorNote>}
        {!profile && !err && (
          <div className="space-y-3" role="status" aria-label="Loading the learner model">
            <Skeleton className="h-16 w-full" /><Skeleton className="h-40 w-full" /><Skeleton className="h-40 w-full" />
          </div>
        )}

        {profile && (
          <>
            {/* Summary: counts of what is stored, nothing derived beyond sums. */}
            <div className="grid grid-cols-2 gap-x-6 gap-y-5 rounded-lg border border-line bg-surface-1 px-5 py-5 md:grid-cols-5 md:px-6">
              <Stat label="Misconceptions" value={mis.length} hint="confirmed, distinct" tone={mis.length ? "flag" : undefined} />
              <Stat label="Occurrences" value={mis.reduce((n, m) => n + m.count, 0)} hint="recorded in total" />
              <Stat label="Unverified" value={profile.unverified_count} hint="diagnoses not counted" />
              <Stat label="Concepts with evidence"
                    value={profile.mastery_available ? <>{graded.length}<span className="text-md font-normal text-ink-3"> / {profile.mastery.length}</span></> : "—"}
                    hint="at least one graded answer" />
              <Stat label="Mastered" value={profile.mastery_available ? graded.filter((m) => m.state === "mastered").length : "—"}
                    hint="estimated, uncalibrated" tone={graded.some((m) => m.state === "mastered") ? "ok" : undefined} />
            </div>

            <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px] xl:items-start">
              <div className="min-w-0 space-y-6">
                <Block title="Misconceptions" kind="observed"
                       note="Recorded only when the coach was confident, the answer was backed by your course material and the misconception is in the course taxonomy. Each occurrence is a Learn answer or a wrong check-question answer."
                       right={profile.unverified_count > 0 ? <Tag>{profile.unverified_count} unverified, not counted</Tag> : undefined}>
                  {mis.length === 0 ? (
                    <div className="p-5 md:p-6">
                      <EmptyState title="No confirmed misconceptions yet">
                        Answer a question on the <Link href="/learn" className="text-coach-hi underline-offset-4 hover:underline">Learn page</Link>. Low-confidence and unclassified diagnoses are never recorded here.
                      </EmptyState>
                    </div>
                  ) : (
                    <ul className="divide-y divide-line">
                      {mis.map((m) => {
                        const obs = history[m.misconception_id];
                        const learn = obs?.filter((o) => o.source_type === "attempt").length;
                        return (
                          <li key={m.misconception_id} className="px-5 py-4 md:px-6">
                            <div className="flex items-start justify-between gap-4">
                              <div className="min-w-0">
                                <h3 className="text-md font-semibold tracking-tight"><MathText text={m.name} /></h3>
                                <div className="mt-0.5 text-sm text-ink-2">{names.concept(m.concept_id)}</div>
                              </div>
                              <div className="shrink-0 text-right">
                                <div className="font-mono text-xl font-semibold tabular text-flag">{m.count}×</div>
                                <div className="text-xs text-ink-3">recorded</div>
                              </div>
                            </div>
                            <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2">
                              <Dots obs={obs} count={m.count} />
                              <span className="text-xs text-ink-2">
                                {obs ? <>{learn} Learn answer{learn === 1 ? "" : "s"} · {obs.length - (learn ?? 0)} wrong check answer{obs.length - (learn ?? 0) === 1 ? "" : "s"} · </> : null}
                                first {when(m.first_seen)} · last {when(m.last_seen)}
                              </span>
                            </div>
                            <div className="mt-3">
                              <Disclosure summary={<span className="text-sm text-ink-2 group-hover:text-ink">Occurrence timeline</span>}>
                                <OccurrenceList obs={obs} onNeed={() => loadHistory(m.misconception_id)} traceOf={traceOf} />
                              </Disclosure>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </Block>

                <Block title="Concept mastery" kind="inferred"
                       note={`An estimate, not a measurement: Bayesian Knowledge Tracing over your graded check-question and practice answers, with uncalibrated parameters. A value is shown from ${MIN_GRADED} graded answers on a concept; "Mastered" needs ${pct(MASTERED_AT)} or more on at least 2 different questions.`}>
                  {!profile.mastery_available ? (
                    <p className="p-5 text-sm text-ink-2 md:p-6">Mastery tracking is not available right now. No estimate is shown rather than a made-up one.</p>
                  ) : profile.mastery.length === 0 ? (
                    <p className="p-5 text-sm text-ink-2 md:p-6">The course taxonomy is not loaded yet.</p>
                  ) : (
                    <>
                      {graded.length === 0 ? (
                        <p className="p-5 text-sm text-ink-2 md:p-6">
                          No graded answers yet. Answer a check question on the Learn page or try <Link href="/practice" className="text-coach-hi underline-offset-4 hover:underline">Practice</Link>.
                        </p>
                      ) : (
                        <ul className="divide-y divide-line">
                          {graded.map((m) => <MasteryRow key={m.concept_id} m={m} name={names.concept(m.concept_id)} />)}
                        </ul>
                      )}
                      {untouched.length > 0 && (
                        <div className="border-t border-line px-5 py-3.5 md:px-6">
                          <Disclosure summary={<span className="text-sm text-ink-2 group-hover:text-ink">{untouched.length} concept{untouched.length === 1 ? "" : "s"} with no graded answers yet</span>}>
                            <ul className="flex flex-wrap gap-1.5">
                              {untouched.map((m) => (
                                <li key={m.concept_id} className="rounded-sm border border-line px-2 py-0.5 text-xs text-ink-2">{names.concept(m.concept_id)}</li>
                              ))}
                            </ul>
                          </Disclosure>
                        </div>
                      )}
                    </>
                  )}
                </Block>
              </div>

              <Block title="Recent activity" kind="observed" note="Your latest Learn requests, newest first.">
                {attempts.length === 0 ? (
                  <p className="p-5 text-sm text-ink-2">
                    Nothing yet. <Link href="/learn" className="text-coach-hi underline-offset-4 hover:underline">Start on the Learn page</Link>.
                  </p>
                ) : (
                  <ul className="divide-y divide-line">
                    {attempts.map((a) => (
                      <li key={a.attempt_id} className="px-5 py-3">
                        <div className="flex items-center justify-between gap-3">
                          <span className="font-mono text-xs tabular text-ink-2">{when(a.created_at)}</span>
                          <Tag tone={ATTEMPT_TONE[a.status ?? ""] ?? "neutral"}>{a.status ?? "unknown"}</Tag>
                        </div>
                        <div className="mt-1 flex items-end justify-between gap-3">
                          <span className="min-w-0 text-sm">
                            {a.misconception_id ? <MathText text={names.misconception(a.misconception_id)} /> : a.concept_id ? names.concept(a.concept_id) : <span className="text-ink-2">No diagnosis</span>}
                            {a.diagnosis_status && <span className="block text-xs text-ink-3">{a.diagnosis_status.replace(/_/g, " ")}</span>}
                          </span>
                          {a.trace_id && (
                            <Link href={`/inspector?trace=${a.trace_id}`} className="inline-flex shrink-0 items-center gap-0.5 text-xs text-coach-hi underline-offset-4 hover:underline">
                              trace <ArrowUpRight className="h-3 w-3" aria-hidden />
                            </Link>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </Block>
            </div>
          </>
        )}
      </div>
    </Shell>
  );
}

function OccurrenceList({ obs, onNeed, traceOf }: { obs: Observation[] | undefined; onNeed: () => void; traceOf: Record<string, string> }) {
  useEffect(() => {
    if (!obs) onNeed();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!obs) return <Skeleton className="h-4 w-1/2" />;
  if (obs.length === 0) return <p className="text-sm text-ink-2">No observations recorded.</p>;
  return (
    <ol className="relative ml-1 space-y-3 border-l border-line-strong pl-5">
      {obs.map((o, i) => {
        const learn = o.source_type === "attempt";
        const trace = o.attempt_id ? traceOf[o.attempt_id] : undefined;
        return (
          <li key={i} className="relative">
            <span className={`absolute -left-[25.5px] top-1.5 h-2.5 w-2.5 rounded-full ${learn ? "bg-flag" : "border-[1.5px] border-flag bg-surface-1"}`} aria-hidden />
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-sm">
              <span className="font-mono text-xs tabular text-ink-2">{when(o.observed_at)}</span>
              <span>{learn ? "Learn answer" : "Wrong check-question answer"}</span>
              <span className="text-xs text-ink-3">model-reported confidence {pct(o.confidence)}</span>
              {trace && (
                <Link href={`/inspector?trace=${trace}`} className="inline-flex items-center gap-0.5 text-xs text-coach-hi underline-offset-4 hover:underline">
                  trace <ArrowUpRight className="h-3 w-3" aria-hidden />
                </Link>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
