"use client";

// Owner: A (A-031). The learn workflow: question + answer -> POST /api/v1/learn
// (grounded diagnosis, state-dependent intervention, cited explanation, assessment),
// then answer the assessment through B's submissions endpoint (BKT update).
// Everything shown comes from the API responses; nothing is computed or invented here.
// Idempotency: one Idempotency-Key per user action. A retry after an error, or a second click
// on an unchanged request, reuses it (the server replays, nothing is double-counted). Editing the
// text or pressing "Answer again" starts a new action with a new key.
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Shell } from "@/components/Shell";
import { Button, Card, Pill, Select, TextArea } from "@/components/UI";
import { MathText, paragraphs } from "@/components/MathText";
import { ApiError, fetchJson } from "@/lib/api";
import { getSessionUserId, redirectToLogin } from "@/lib/auth";
import { useCourseNames } from "@/lib/courseNames";
import type { components } from "@/lib/api-types";

type S = components["schemas"];
type LearnResponse = S["LearnResponse"];
type SubmissionResult = S["SubmissionResult"];
type Citation = S["CitationOut"];

// Courses with reviewed taxonomies. There is no course-list endpoint yet; the API returns 404 for unknown ids.
const COURSES = [{ value: "llm", label: "Introduction to LLMs" }];

const INTERVENTION: Record<string, { label: string; blurb: string }> = {
  explain_and_check: { label: "Explain and check", blurb: "First time this misconception was recorded: a grounded explanation, then a check question." },
  targeted_contrast: { label: "Targeted contrast", blurb: "This misconception has come up before, so the coach contrasts the mistaken belief with the correct view." },
  prerequisite_remediation: { label: "Review a prerequisite first", blurb: "A prerequisite concept looks weak, so the coach starts there." },
  advance: { label: "Move on", blurb: "Your answer was correct and the concept is established as mastered." },
  clarify: { label: "Clarify", blurb: "The coach was not confident enough to diagnose this answer, so nothing was recorded." },
  general_feedback: { label: "General feedback", blurb: "No specific misconception was confirmed." },
  ungrounded: { label: "No course evidence", blurb: "Nothing in your uploaded material supports an answer, so the coach does not diagnose or record anything." },
  error: { label: "Error", blurb: "" },
};

const DIAGNOSIS: Record<string, { label: string; tone: "good" | "bad" | "default" }> = {
  confirmed: { label: "Misconception confirmed", tone: "bad" },
  no_error: { label: "No error found", tone: "good" },
  low_confidence: { label: "Low confidence: not recorded", tone: "default" },
  unclassified: { label: "Not in the course taxonomy: not recorded", tone: "default" },
};

const VERDICT: Record<string, { label: string; tone: "good" | "bad" | "default" }> = {
  correct: { label: "Correct", tone: "good" },
  partially_correct: { label: "Partially correct", tone: "default" },
  incorrect: { label: "Incorrect", tone: "bad" },
};

const newKey = () => crypto.randomUUID();
const pct = (p: number) => `${Math.round(p * 100)}%`;
const pages = (a: number, b: number) => (a === b ? `p. ${a}` : `pp. ${a}–${b}`);

function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 429) return "Too many requests. Wait a moment and try again.";
    if (e.code === "request_in_progress") return "This request is still being processed. Retry in a few seconds.";
    const retry = e.status >= 500 ? " You can retry: the same request is reused, nothing is double-counted." : "";
    return `${e.message}${retry}${e.requestId ? ` (request ${e.requestId})` : ""}`;
  }
  return "Something went wrong. Check your connection and try again.";
}

/** One entry per source passage; distinct quotes from the same passage are kept, identical ones merged. */
function groupCitations(cs: Citation[]) {
  const groups: { chunkId: string; filename: string; pageStart: number; pageEnd: number; quotes: string[] }[] = [];
  for (const c of cs) {
    let g = groups.find((x) => x.chunkId === c.chunk_id);
    if (!g) {
      g = { chunkId: c.chunk_id, filename: c.filename, pageStart: c.page_start, pageEnd: c.page_end, quotes: [] };
      groups.push(g);
    }
    const q = c.quote?.trim();
    if (q && !g.quotes.includes(q)) g.quotes.push(q);
  }
  return groups;
}

/** Honest BKT presentation (B's rule: an estimate needs 3 graded answers on the concept; "mastered" also needs 2+ different questions). */
function MasteryUpdate({ m, conceptName }: { m: SubmissionResult["mastery"]; conceptName: string }) {
  const established = m.state !== "insufficient_evidence";
  return (
    <div className="rounded-2xl border border-zinc-800/80 p-4">
      <div className="text-xs uppercase tracking-wide text-zinc-500">Mastery · {conceptName}</div>
      {established ? (
        <>
          <div className="mt-1 flex items-center gap-3">
            <span className="text-lg font-semibold">{pct(m.p_before)} → {pct(m.p_after)}</span>
            <Pill tone={m.state === "mastered" ? "good" : "default"}>{m.state === "mastered" ? "Mastered" : "Learning"}</Pill>
          </div>
          <div className="mt-2 h-2 w-full rounded-full bg-zinc-900">
            <div className="h-2 rounded-full bg-zinc-300" style={{ width: pct(m.p_after) }} />
          </div>
        </>
      ) : (
        <div className="mt-1 text-base font-semibold">Not enough evidence yet</div>
      )}
      <div className="mt-2 text-sm text-zinc-400">
        {m.n_observations} graded answer{m.n_observations === 1 ? "" : "s"} on this concept so far.
        {!established && " An estimate is shown from 3 graded answers on."}
      </div>
      {!established && (
        <div className="mt-1 text-xs text-zinc-500">
          Provisional internal value: {pct(m.p_before)} → {pct(m.p_after)}. Not a mastery estimate yet.
        </div>
      )}
      <div className="mt-1 text-xs text-zinc-500">Bayesian Knowledge Tracing with uncalibrated parameters.</div>
    </div>
  );
}

export default function LearnPage() {
  const [ready, setReady] = useState(false);
  const [course, setCourse] = useState(COURSES[0].value);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [key, setKey] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [res, setRes] = useState<LearnResponse | null>(null);

  const [subAnswer, setSubAnswer] = useState("");
  const [subKey, setSubKey] = useState<string>("");
  const [subBusy, setSubBusy] = useState(false);
  const [subErr, setSubErr] = useState<string | null>(null);
  const [sub, setSub] = useState<SubmissionResult | null>(null);

  const names = useCourseNames(course);
  const { loadConcept } = names;

  useEffect(() => {
    (async () => {
      if (!(await getSessionUserId())) return redirectToLogin();
      setReady(true);
    })();
  }, []);

  useEffect(() => {
    loadConcept(res?.diagnosis.concept_id);
  }, [res, loadConcept]);

  function edit(setter: (v: string) => void) {
    return (v: string) => {
      setter(v.slice(0, 4000));
      setKey(null); // changed request = new action
    };
  }

  async function submitLearn(fresh = false) {
    if (busy || !question.trim()) return;
    const k = fresh || !key ? newKey() : key;
    setKey(k);
    setBusy(true);
    setErr(null);
    setRes(null);
    setSub(null);
    setSubAnswer("");
    setSubErr(null);
    try {
      const r = await fetchJson<LearnResponse>("/api/v1/learn", {
        method: "POST",
        headers: { "Idempotency-Key": k },
        body: { course_id: course, question, student_answer: answer.trim() ? answer : null },
      });
      setRes(r);
      setSubKey(newKey()); // one key per check question: retries and double clicks reuse it
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function submitAssessment(id: string) {
    if (subBusy || !subAnswer.trim()) return;
    setSubBusy(true);
    setSubErr(null);
    try {
      setSub(await fetchJson<SubmissionResult>(`/api/v1/assessments/${id}/submissions`, {
        method: "POST",
        body: { answer: subAnswer, idempotency_key: subKey },
      }));
    } catch (e) {
      setSubErr(errorText(e));
    } finally {
      setSubBusy(false);
    }
  }

  function startOver() {
    setRes(null);
    setSub(null);
    setAnswer("");
    setKey(null);
    setErr(null);
  }

  const citations = useMemo(() => groupCitations(res?.explanation?.citations ?? []), [res]);
  if (!ready) return null;
  const d = res?.diagnosis;
  const item = res?.assessment ?? null;
  const lc = res?.learner_context;
  const iv = res ? INTERVENTION[res.intervention.type] : null;
  const submitted = !!res && !!key; // the shown result belongs to the current key

  return (
    <Shell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold">Learn</h1>
          <p className="mt-1 max-w-3xl text-sm text-zinc-400">
            Ask a question about your course and give your own answer. The coach checks it against your uploaded
            material, remembers misconceptions it is confident about, and adapts the next step to your history.
          </p>
        </div>

        <Card title="Your question and answer">
          <div className="space-y-3">
            <Select value={course} onChange={(v) => { setCourse(v); setKey(null); }} options={COURSES} />
            <TextArea value={question} onChange={edit(setQuestion)} rows={2}
                      placeholder="Question, e.g. Why are the attention scores divided by √dₖ?" />
            <TextArea value={answer} onChange={edit(setAnswer)} rows={4}
                      placeholder="Your answer (optional: leave empty to just ask)" />
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={() => submitLearn()} disabled={busy || !question.trim() || (submitted && !err)}>
                {busy ? "Checking against your material…" : err && key ? "Retry" : submitted ? "Submitted" : "Submit"}
              </Button>
              {res && (
                <Button variant="ghost" onClick={() => submitLearn(true)} disabled={busy}>
                  Answer again
                </Button>
              )}
              {res && <Button variant="ghost" onClick={startOver} disabled={busy}>Clear answer</Button>}
              <span className="text-xs text-zinc-500">
                No course material yet? <Link href="/knowledge" className="underline">Upload PDFs</Link>
              </span>
            </div>
            {busy && (
              <p className="text-xs text-zinc-500" role="status">
                Retrieving passages, diagnosing, explaining and writing a check question. This usually takes 10–30 s.
              </p>
            )}
            {err && <p className="text-sm text-rose-300" role="alert">{err}</p>}
          </div>
        </Card>

        {res && iv && lc && (
          <>
            <Card title="Diagnosis"
                  right={d?.status ? <Pill tone={DIAGNOSIS[d.status]?.tone}>{DIAGNOSIS[d.status]?.label ?? d.status}</Pill>
                                   : <Pill tone="bad">No diagnosis</Pill>}>
              {d?.status ? (
                <div className="space-y-3">
                  <div className="grid gap-3 text-sm sm:grid-cols-2">
                    {d.concept_id && (
                      <div>
                        <div className="text-xs uppercase tracking-wide text-zinc-500">Concept</div>
                        <div>{names.concept(d.concept_id)}</div>
                      </div>
                    )}
                    {d.misconception_id && (
                      <div>
                        <div className="text-xs uppercase tracking-wide text-zinc-500">Misconception</div>
                        <div><MathText text={names.misconception(d.misconception_id)} /></div>
                      </div>
                    )}
                  </div>
                  {d.rationale && <p className="text-sm leading-relaxed text-zinc-300"><MathText text={d.rationale} /></p>}
                  <p className="text-xs text-zinc-500">
                    {d.confidence != null && <>Confidence {pct(d.confidence)} · </>}
                    {res.grounding.chunk_count} passage{res.grounding.chunk_count === 1 ? "" : "s"} retrieved from your material
                    {res.grounding.status !== "grounded" && <> · {res.grounding.status.replace("_", " ")}</>}
                  </p>
                </div>
              ) : (
                <p className="text-sm text-zinc-300">{iv.blurb}</p>
              )}
            </Card>

            <Card title="What the coach did next" right={<Pill>{iv.label}</Pill>}>
              {iv.blurb && res.status !== "ungrounded" && <p className="text-sm text-zinc-300">{iv.blurb}</p>}
              <div className="mt-4 grid gap-3 text-sm sm:grid-cols-3">
                <div className="rounded-2xl border border-zinc-900 p-3">
                  <div className="text-xs text-zinc-500">Recorded occurrences of this misconception</div>
                  <div className="mt-1 text-lg font-semibold">{lc.misconception_count}</div>
                  <div className="text-xs text-zinc-500">including this answer and earlier wrong check answers</div>
                </div>
                <div className="rounded-2xl border border-zinc-900 p-3">
                  <div className="text-xs text-zinc-500">Concept mastery</div>
                  <div className="mt-1 text-lg font-semibold">
                    {lc.concept_mastery == null ? "—"
                      : lc.mastery_state === "insufficient_evidence" || lc.mastery_state == null ? "Not enough evidence"
                      : pct(lc.concept_mastery)}
                  </div>
                  <div className="text-xs text-zinc-500">from graded check answers</div>
                </div>
                <div className="rounded-2xl border border-zinc-900 p-3">
                  <div className="text-xs text-zinc-500">Weak prerequisites</div>
                  <div className="mt-1 font-semibold">
                    {lc.weak_prerequisites.length ? lc.weak_prerequisites.map(names.concept).join(", ") : "None"}
                  </div>
                </div>
              </div>
            </Card>

            {res.explanation && (
              <Card title="Explanation" subtitle="Grounded in your course material">
                <div className="space-y-3 text-[15px] leading-relaxed text-zinc-200">
                  {paragraphs(res.explanation.text).map((p, i) => (
                    <p key={i}>
                      {p.label && <span className="font-semibold text-zinc-50">{p.label}: </span>}
                      <MathText text={p.body} />
                    </p>
                  ))}
                </div>
                {citations.length > 0 && (
                  <div className="mt-5 border-t border-zinc-900 pt-4">
                    <div className="text-xs uppercase tracking-wide text-zinc-500">Sources</div>
                    <ol className="mt-2 space-y-3">
                      {citations.map((g, i) => (
                        <li key={g.chunkId} className="text-sm">
                          <div className="text-zinc-300">
                            <span className="mr-2 text-zinc-500">[{i + 1}]</span>
                            {g.filename} · {pages(g.pageStart, g.pageEnd)}
                          </div>
                          {g.quotes.map((q, j) => (
                            <blockquote key={j} className="ml-6 mt-1 border-l-2 border-zinc-800 pl-3 text-zinc-400">
                              “{q}”
                            </blockquote>
                          ))}
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
              </Card>
            )}

            {item && (
              <Card title="Check your understanding"
                    subtitle={`${names.concept(item.concept_id)}${item.target_misconception_id ? " · targets this misconception" : ""}`}>
                <p className="text-[15px] leading-relaxed"><MathText text={item.question} /></p>
                {item.kind === "mcq" && item.options ? (
                  <div className="mt-4 space-y-2">
                    {item.options.map((o) => (
                      <label key={o} className={`flex cursor-pointer items-start gap-3 rounded-2xl border p-3 text-sm transition ${subAnswer === o ? "border-zinc-500 bg-zinc-900/60" : "border-zinc-800/80 hover:bg-zinc-900/40"}`}>
                        <input type="radio" name="mcq" value={o} checked={subAnswer === o} disabled={!!sub}
                               onChange={() => setSubAnswer(o)} className="mt-1" />
                        <span><MathText text={o} /></span>
                      </label>
                    ))}
                  </div>
                ) : (
                  <div className="mt-4">
                    <TextArea value={subAnswer} onChange={(v) => !sub && setSubAnswer(v.slice(0, 4000))} rows={4}
                              placeholder="Your answer (1–3 sentences)" />
                  </div>
                )}
                {!sub && (
                  <div className="mt-4">
                    <Button onClick={() => submitAssessment(item.assessment_id)} disabled={subBusy || !subAnswer.trim()}>
                      {subBusy ? "Grading…" : subErr ? "Retry" : "Submit answer"}
                    </Button>
                  </div>
                )}
                {subErr && <p className="mt-3 text-sm text-rose-300" role="alert">{subErr}</p>}
                {sub && (
                  <div className="mt-5 space-y-3 border-t border-zinc-900 pt-4">
                    <Pill tone={VERDICT[sub.verdict]?.tone}>{VERDICT[sub.verdict]?.label ?? sub.verdict}</Pill>
                    <p className="text-sm leading-relaxed text-zinc-200"><MathText text={sub.feedback} /></p>
                    <MasteryUpdate m={sub.mastery} conceptName={names.concept(sub.mastery.concept_id)} />
                  </div>
                )}
              </Card>
            )}

            <div className="flex flex-wrap gap-4 text-sm">
              <Link href={`/inspector?trace=${res.trace_id}`} className="underline underline-offset-4">How the coach decided (trace)</Link>
              <Link href="/profile" className="underline underline-offset-4">Your profile</Link>
            </div>
          </>
        )}
      </div>
    </Shell>
  );
}
