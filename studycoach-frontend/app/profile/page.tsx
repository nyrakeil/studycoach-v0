"use client";

// A-032: cognitive profile. Confirmed misconceptions with their append-only
// history, concept mastery (from B's BKT engine) and the count of unverified
// diagnoses. Rules: no percentage for "insufficient evidence"; when the mastery
// engine is unavailable, say so instead of showing numbers.
import { useEffect, useState } from "react";
import { Shell } from "@/components/Shell";
import { Card, Pill } from "@/components/UI";
import { ApiError, fetchJson } from "@/lib/api";
import { getSessionUserId, redirectToLogin } from "@/lib/auth";
import type { components } from "@/lib/api-types";

type Profile = components["schemas"]["ProfileOut"];
type Mastery = components["schemas"]["MasteryEstimate"];
type Observation = components["schemas"]["ObservationOut"];

const COURSE_ID = "llm"; // demo course; course picker arrives with B's course list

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
          <Pill>Course: {COURSE_ID}</Pill>
        </div>

        {err && <div className="text-sm text-rose-300">{err}</div>}

        {profile && (
          <>
            <Card
              title="Confirmed misconceptions"
              subtitle="Only diagnoses the coach was confident about and could match to the course taxonomy."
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
                          <span className="text-sm font-semibold">{m.name}</span>
                          <span className="text-sm">{m.count}×</span>
                        </div>
                        <div className="mt-1 flex justify-between text-xs text-zinc-500">
                          <span className="font-mono">{m.concept_id}</span>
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
                                    {o.source_type === "attempt" ? "explanation request" : "practice answer"}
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

            <Card title="Concept mastery" subtitle="Estimated from graded practice answers (Bayesian Knowledge Tracing).">
              {!profile.mastery_available ? (
                <div className="text-sm text-zinc-500">
                  Mastery tracking is not available yet. No estimate is shown rather than a made-up one.
                </div>
              ) : profile.mastery.length === 0 ? (
                <div className="text-sm text-zinc-500">No concepts for this course yet.</div>
              ) : (
                <ul className="divide-y divide-zinc-900">
                  {profile.mastery.map((m) => (
                    <li key={m.concept_id} className="flex items-center justify-between py-2">
                      <span className="font-mono text-sm">{m.concept_id}</span>
                      <MasteryValue m={m} />
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </>
        )}
      </div>
    </Shell>
  );
}
