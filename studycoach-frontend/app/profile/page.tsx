"use client";

// A-032: cognitive profile. Confirmed misconceptions with their append-only
// history, concept mastery (from B's BKT engine) and the count of unverified
// diagnoses. Rules: no percentage for "insufficient evidence"; when the mastery
// engine is unavailable, say so instead of showing numbers.
import Link from "next/link";
import { useEffect, useState } from "react";
import { Shell } from "@/components/Shell";
import { Card, Pill } from "@/components/UI";
import { ApiError, fetchJson } from "@/lib/api";
import { getSessionUserId, redirectToLogin } from "@/lib/auth";
import { useCourseNames } from "@/lib/courseNames";
import { MathText } from "@/components/MathText";
import type { components } from "@/lib/api-types";

type Profile = components["schemas"]["ProfileOut"];
type Mastery = components["schemas"]["MasteryEstimate"];
type Observation = components["schemas"]["ObservationOut"];

const COURSE_ID = "llm"; // demo course; course picker arrives with B's course list
const COURSE_NAME = "Introduction to LLMs";

function errorText(e: unknown, fallback: string): string {
  if (e instanceof ApiError) return e.requestId ? `${e.message} (request ${e.requestId})` : e.message;
  return fallback;
}

function MasteryValue({ m }: { m: Mastery }) {
  if (m.state === "insufficient_evidence") {
    return (
      <span className="text-xs text-zinc-400">
        Insufficient evidence ({m.n_observations} of 3 graded answers)
      </span>
    );
  }
  return (
    <span className="flex items-center gap-2">
      <span className="text-sm font-semibold">{Math.round(m.p_mastery * 100)}%</span>
      <Pill tone={m.state === "mastered" ? "good" : "default"}>{m.state === "mastered" ? "Mastered" : "Learning"}</Pill>
    </span>
  );
}

export default function ProfilePage() {
  const [ready, setReady] = useState(false);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [history, setHistory] = useState<Record<string, Observation[]>>({});
  const [openId, setOpenId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const names = useCourseNames(COURSE_ID);

  useEffect(() => {
    (async () => {
      if (!(await getSessionUserId())) return redirectToLogin();
      setReady(true);
      try {
        setProfile(await fetchJson<Profile>(`/api/v1/profile?course_id=${COURSE_ID}`));
      } catch (e) {
        setErr(errorText(e, "Failed to load profile"));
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

  async function toggle(id: string) {
    if (openId === id) return setOpenId(null);
    setOpenId(id);
    if (history[id]) return;
    try {
      const rows = await fetchJson<Observation[]>(
        `/api/v1/profile/misconceptions/${encodeURIComponent(id)}/observations`,
      );
      setHistory((h) => ({ ...h, [id]: rows ?? [] }));
    } catch (e) {
      setErr(errorText(e, "Failed to load history"));
    }
  }

  if (!ready) return null;

  return (
    <Shell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-2xl font-semibold">Your learning profile</div>
            <div className="text-sm text-zinc-400">What the coach has confirmed about your understanding.</div>
          </div>
          <Pill>{COURSE_NAME}</Pill>
        </div>

        {err && <div className="text-sm text-rose-300">{err}</div>}

        {!profile && !err && <div className="text-sm text-zinc-400" role="status">Loading your profile…</div>}

        {profile && (
          <>
            <Card
              title="Confirmed misconceptions"
              subtitle="Only diagnoses the coach was confident about, backed by your course material and matched to the course taxonomy. Each occurrence is a Learn answer or a wrong check-question answer; open one to see them."
              right={
                profile.unverified_count > 0 ? (
                  <Pill>{profile.unverified_count} unverified, not counted</Pill>
                ) : undefined
              }
            >
              {profile.misconceptions.length === 0 ? (
                <div className="text-sm text-zinc-500">No confirmed misconceptions yet.</div>
              ) : (
                <ul className="space-y-2">
                  {profile.misconceptions.map((m) => (
                    <li key={m.misconception_id} className="rounded-2xl border border-zinc-900 bg-zinc-950">
                      <button onClick={() => toggle(m.misconception_id)} className="w-full px-4 py-3 text-left">
                        <div className="flex items-center justify-between gap-3">
                          <span className="text-sm font-semibold"><MathText text={m.name} /></span>
                          <span className="text-sm" title="recorded occurrences">{m.count}×</span>
                        </div>
                        <div className="mt-1 flex justify-between text-xs text-zinc-500">
                          <span>{names.concept(m.concept_id)}</span>
                          <span>last seen {new Date(m.last_seen).toLocaleString()}</span>
                        </div>
                      </button>
                      {openId === m.misconception_id && (
                        <div className="border-t border-zinc-900 px-4 py-3 text-xs text-zinc-400">
                          {!history[m.misconception_id] ? (
                            "loading…"
                          ) : history[m.misconception_id].length === 0 ? (
                            "No observations recorded."
                          ) : (
                            <ul className="space-y-1">
                              {history[m.misconception_id].map((o, i) => (
                                <li key={i} className="flex justify-between">
                                  <span>
                                    {new Date(o.observed_at).toLocaleString()} ·{" "}
                                    {o.source_type === "attempt" ? "Learn answer" : "check-question answer"}
                                  </span>
                                  <span>confidence {o.confidence.toFixed(2)}</span>
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card title="Recent attempts" subtitle="Your last learn requests; open one to see every step the coach took.">
              {(profile.recent_attempts ?? []).length === 0 ? (
                <div className="text-sm text-zinc-500">
                  No attempts yet. <Link href="/learn" className="underline">Start on the Learn page</Link>.
                </div>
              ) : (
                <ul className="divide-y divide-zinc-900">
                  {(profile.recent_attempts ?? []).map((a) => (
                    <li key={a.attempt_id} className="flex items-center justify-between gap-3 py-2 text-sm">
                      <span className="text-zinc-400">{new Date(a.created_at).toLocaleString()}</span>
                      <span className="flex-1 truncate text-xs">{a.misconception_id ? <MathText text={names.misconception(a.misconception_id)} /> : a.concept_id ? names.concept(a.concept_id) : "No diagnosis"}</span>
                      <Pill tone={a.status === "failed" ? "bad" : a.status === "completed" ? "good" : "default"}>
                        {a.status ?? "unknown"}
                      </Pill>
                      {a.trace_id && <Link href={`/inspector?trace=${a.trace_id}`} className="text-xs underline">trace</Link>}
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card title="Concept mastery" subtitle="Estimated from graded check-question and practice answers with Bayesian Knowledge Tracing (uncalibrated parameters). An estimate is shown from 3 graded answers on a concept; “Mastered” also needs answers on at least 2 different questions.">
              {!profile.mastery_available ? (
                <div className="text-sm text-zinc-500">
                  Mastery tracking is not available yet. No estimate is shown rather than a made-up one.
                </div>
              ) : profile.mastery.length === 0 ? (
                <div className="text-sm text-zinc-500">The course taxonomy is not loaded yet.</div>
              ) : (
                <ul className="divide-y divide-zinc-900">
                  {profile.mastery.filter((m) => m.n_observations > 0).map((m) => (
                    <li key={m.concept_id} className="flex items-center justify-between py-2">
                      <span className="text-sm">{names.concept(m.concept_id)}</span>
                      <MasteryValue m={m} />
                    </li>
                  ))}
                </ul>
              )}
              {profile.mastery_available && profile.mastery.length > 0 && (
                <div className="mt-3 text-sm text-zinc-500">
                  {profile.mastery.every((m) => m.n_observations === 0)
                    ? "No graded answers yet. Answer a check question on the Learn page or try Practice."
                    : `${profile.mastery.filter((m) => m.n_observations === 0).length} other concepts have no graded answers yet.`}
                </div>
              )}
            </Card>
          </>
        )}
      </div>
    </Shell>
  );
}
