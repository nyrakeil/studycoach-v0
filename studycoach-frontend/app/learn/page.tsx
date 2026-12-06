"use client";

// Owner: A (A-031). The learn workflow: question + answer -> POST /api/v1/learn
// (grounded diagnosis, state-dependent intervention, cited explanation, assessment),
// then answer the assessment through B's submissions endpoint (BKT update).
// Everything shown comes from the API responses; nothing is computed or invented here.
// Idempotency: one Idempotency-Key per user action. A retry after an error, or a second click
// on an unchanged request, reuses it (the server replays, nothing is double-counted). Editing the
// text or pressing "Answer again" starts a new action with a new key.
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowRight, CornerDownLeft, FileText, RotateCcw } from "lucide-react";
import { Shell } from "@/components/Shell";
import { Button, Select } from "@/components/UI";
import { MathText, paragraphs } from "@/components/MathText";
import { Disclosure, ErrorNote, Meter, Segments, Tag, type Tone } from "@/components/ui/kit";
import {
  LearnerModel, MIN_GRADED, PipelinePending, PipelineTrace, Recurrence, Section, Signal, pct,
  type Profile, type TraceDetail,
} from "@/components/learn/parts";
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

const DIAGNOSIS: Record<string, { label: string; tone: Tone }> = {
  confirmed: { label: "Misconception confirmed", tone: "flag" },
  no_error: { label: "No error found", tone: "ok" },
  low_confidence: { label: "Low confidence: not recorded", tone: "neutral" },
  unclassified: { label: "Not in the course taxonomy: not recorded", tone: "neutral" },
};

const VERDICT: Record<string, { label: string; tone: Tone }> = {
  correct: { label: "Correct", tone: "ok" },
  partially_correct: { label: "Partially correct", tone: "flag" },
  incorrect: { label: "Incorrect", tone: "danger" },
};

const GROUNDING: Record<string, { label: string; tone: Tone }> = {
  grounded: { label: "Grounded", tone: "evidence" },
  partially_grounded: { label: "Partially grounded", tone: "flag" },
  ungrounded: { label: "No course evidence", tone: "danger" },
};

const NEXT: Record<string, string> = { remediate: "Remediate", practice_more: "Practice more", advance: "Move on" };

// Starter questions per course (they only prefill the question field).
const EXAMPLES: Record<string, string[]> = {
  llm: [
    "Why are the attention scores divided by sqrt(d_k)?",
    "What does the softmax do in the attention formula?",
    "Why do transformers need positional encodings?",
  ],
};

const newKey = () => crypto.randomUUID();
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

/** Mastery after a graded check answer. B's rule: an estimate needs 3 graded answers on the concept;
 *  "mastered" also needs 2+ different questions. Below that no percentage is shown to the student, only the
 *  graded-answer count toward the minimum (the stored BKT value stays in the API and the Inspector). */
function MasteryUpdate({ m, conceptName }: { m: SubmissionResult["mastery"]; conceptName: string }) {
  const established = m.state !== "insufficient_evidence";
  return (
    <div className="border-l-2 border-coach-line pl-4">
      <div className="eyebrow">Estimated mastery · {conceptName}</div>
      {established ? (
        <>
          <div className="mt-1.5 flex items-center gap-3">
            <span className="text-xl font-semibold tracking-tight tabular">
              <span className="text-ink-3">{pct(m.p_before)}</span> <ArrowRight className="inline h-4 w-4 text-ink-3" aria-hidden /> {pct(m.p_after)}
            </span>
            <Tag tone={m.state === "mastered" ? "ok" : "coach"}>{m.state === "mastered" ? "Mastered" : "Learning"}</Tag>
          </div>
          <div className="mt-2 max-w-xs"><Meter value={m.p_after} tone={m.state === "mastered" ? "ok" : "coach"} label={`Estimated mastery of ${conceptName}`} /></div>
        </>
      ) : (
        <>
          <div className="mt-1.5 text-lg font-semibold tracking-tight">Not enough evidence yet</div>
          <div className="mt-2"><Segments n={m.n_observations} of={MIN_GRADED} label={`${m.n_observations} of ${MIN_GRADED} graded answers`} /></div>
        </>
      )}
      <p className="mt-2 text-xs leading-relaxed text-ink-3">
        {established
          ? `${m.n_observations} graded answer${m.n_observations === 1 ? "" : "s"} on this concept so far.`
          : `${m.n_observations} of ${MIN_GRADED} graded answers on this concept so far.`}
        {!established && ` An estimate is shown from ${MIN_GRADED} graded answers on.`}
        {" "}Bayesian Knowledge Tracing with uncalibrated parameters.
      </p>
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

  const [profile, setProfile] = useState<Profile | null | "unavailable">(null);
  const [trace, setTrace] = useState<TraceDetail | null | "unavailable">(null);

  const names = useCourseNames(course);
  const loadProfile = useCallback(() => {
    fetchJson<Profile>(`/api/v1/profile?course_id=${encodeURIComponent(course)}`)
      .then(setProfile)
      .catch(() => setProfile((p) => (p && p !== "unavailable" ? p : "unavailable")));
  }, [course]);
  const { loadConcept } = names;

  useEffect(() => {
    (async () => {
      if (!(await getSessionUserId())) return redirectToLogin();
      setReady(true);
      loadProfile();
    })();
  }, [loadProfile]);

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
    setTrace(null);
    try {
      const r = await fetchJson<LearnResponse>("/api/v1/learn", {
        method: "POST",
        headers: { "Idempotency-Key": k },
        body: { course_id: course, question, student_answer: answer.trim() ? answer : null },
      });
      setRes(r);
      setSubKey(newKey()); // one key per check question: retries and double clicks reuse it
      // Read-only follow-ups: the stored trace (real stage timings) and the updated learner model.
      fetchJson<TraceDetail>(`/api/v1/traces/${r.trace_id}`).then(setTrace).catch(() => setTrace("unavailable"));
      loadProfile();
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
      loadProfile();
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
  const canSubmit = !busy && !!question.trim() && !(submitted && !err);
  const est = d?.concept_id && profile && profile !== "unavailable"
    ? profile.mastery.find((m) => m.concept_id === d.concept_id) ?? null : null;
  const established = !!lc && lc.concept_mastery != null && !!lc.mastery_state && lc.mastery_state !== "insufficient_evidence";
  const onKey = (e: React.KeyboardEvent) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && canSubmit) submitLearn();
  };
  const field = "block w-full resize-none bg-transparent px-5 text-md leading-relaxed text-ink placeholder:text-ink-3 focus:outline-none md:px-7";

  return (
    <Shell>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_300px] lg:items-start xl:gap-8">
        <div className="min-w-0 space-y-6">
          {/* Composer */}
          <form onSubmit={(e) => { e.preventDefault(); if (canSubmit) submitLearn(); }}
                className="overflow-hidden rounded-lg border border-line bg-surface-1 shadow-raised transition focus-within:border-coach-line">
            <label className="block pt-5">
              <span className="eyebrow block px-5 pb-1.5 md:px-7">Question</span>
              <textarea value={question} onChange={(e) => edit(setQuestion)(e.target.value)} onKeyDown={onKey} rows={2}
                        placeholder="Ask something about your course" className={`${field} text-lg font-medium`} />
            </label>
            <label className="mt-3 block border-t border-line pt-4">
              <span className="eyebrow block px-5 pb-1.5 md:px-7">Your answer <span className="normal-case text-ink-3">· optional, but it is what the coach diagnoses</span></span>
              <textarea value={answer} onChange={(e) => edit(setAnswer)(e.target.value)} onKeyDown={onKey} rows={4}
                        placeholder="Explain it in your own words. Leave empty to just ask." className={field} />
            </label>
            <div className="flex flex-wrap items-center gap-2 border-t border-line bg-surface-2/50 px-5 py-3 md:px-7">
              <Button type="submit" disabled={!canSubmit}>
                {busy ? "Working…" : err && key ? "Retry" : submitted ? "Submitted" : "Check my answer"}
                {!busy && !submitted && <CornerDownLeft className="h-3.5 w-3.5 opacity-70" aria-hidden />}
              </Button>
              {res && (
                <Button variant="ghost" onClick={() => submitLearn(true)} disabled={busy}>
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden /> Answer again
                </Button>
              )}
              {res && <Button variant="ghost" onClick={startOver} disabled={busy}>Clear answer</Button>}
              {COURSES.length > 1 && (
                <div className="w-56"><Select value={course} onChange={(v) => { setCourse(v); setKey(null); }} options={COURSES} /></div>
              )}
              <span className="ml-auto hidden text-xs text-ink-3 sm:inline">
                <kbd className="rounded-sm border border-line-strong px-1 font-mono text-2xs">Ctrl/⌘ Enter</kbd> to submit
              </span>
            </div>
          </form>

          {err && (
            <ErrorNote action={key ? <Button variant="ghost" onClick={() => submitLearn()} disabled={busy}>Retry</Button> : undefined}>
              {err}
            </ErrorNote>
          )}

          {!res && !busy && !err && (
            <div className="px-1">
              <div className="eyebrow">Try one</div>
              <div className="mt-2 flex flex-wrap gap-2">
                {(EXAMPLES[course] ?? []).map((q) => (
                  <button key={q} type="button" onClick={() => edit(setQuestion)(q)}
                          className="rounded-md border border-line px-3 py-1.5 text-left text-sm text-ink-2 transition hover:border-line-strong hover:bg-surface-1 hover:text-ink">
                    <MathText text={q} />
                  </button>
                ))}
              </div>
              <p className="mt-4 max-w-[62ch] text-sm leading-relaxed text-ink-3">
                The coach answers only from your uploaded material, records a misconception only when it is confident
                and the misconception is in the course taxonomy, and picks the next step from your history.{" "}
                <Link href="/knowledge" className="text-ink-2 underline underline-offset-4 hover:text-ink">Upload course PDFs</Link>
              </p>
            </div>
          )}

          {busy && (
            <div className="rounded-lg border border-line bg-surface-1 p-5 lg:hidden"><PipelinePending withAnswer={!!answer.trim()} /></div>
          )}

          {res && iv && lc && (
            <article className="animate-fade-in overflow-hidden rounded-lg border border-line bg-surface-1">
              {/* Evidence */}
              <Section label="Course evidence" right={<Tag tone={GROUNDING[res.grounding.status]?.tone}>{GROUNDING[res.grounding.status]?.label ?? res.grounding.status}</Tag>}>
                <div className="flex flex-wrap items-end gap-x-10 gap-y-4">
                  <div>
                    <div className="text-xl font-semibold tracking-tight tabular text-evidence">{res.grounding.chunk_count}</div>
                    <div className="text-xs text-ink-3">passage{res.grounding.chunk_count === 1 ? "" : "s"} retrieved</div>
                  </div>
                  {res.grounding.top_score != null && (
                    <div className="w-44">
                      <div className="flex items-baseline justify-between">
                        <span className="text-xl font-semibold tracking-tight tabular">{res.grounding.top_score.toFixed(2)}</span>
                        <span className="font-mono text-2xs text-ink-3">cosine similarity</span>
                      </div>
                      <div className="mt-1.5"><Meter value={res.grounding.top_score} tone="evidence" label="Similarity of the best matching passage" /></div>
                      <div className="mt-1 text-xs text-ink-3">best matching passage</div>
                    </div>
                  )}
                  <div>
                    <div className="text-xl font-semibold tracking-tight tabular">{citations.length}</div>
                    <div className="text-xs text-ink-3">passage{citations.length === 1 ? "" : "s"} cited in the explanation</div>
                  </div>
                </div>
              </Section>

              {/* Diagnosis */}
              <Section label="Diagnosis"
                       right={d?.status ? <Tag tone={DIAGNOSIS[d.status]?.tone}>{DIAGNOSIS[d.status]?.label ?? d.status}</Tag> : <Tag>No diagnosis</Tag>}>
                {d?.status ? (
                  <>
                    {d.misconception_id ? (
                      <h3 className="text-xl font-semibold leading-snug tracking-tight"><MathText text={names.misconception(d.misconception_id)} /></h3>
                    ) : (
                      <h3 className="text-xl font-semibold leading-snug tracking-tight">{DIAGNOSIS[d.status]?.label ?? d.status}</h3>
                    )}
                    {d.concept_id && <div className="mt-1 text-sm text-ink-2">Concept · {names.concept(d.concept_id)}</div>}
                    {d.rationale && <p className="prose-coach mt-3 text-base text-ink-2"><MathText text={d.rationale} /></p>}

                    <div className="mt-5 grid divide-y divide-line border-t border-line pt-1 sm:grid-cols-3 sm:divide-x sm:divide-y-0 sm:pt-5">
                      <Signal label="Model confidence" source="model-reported" value={d.confidence != null ? pct(d.confidence) : "—"}
                              viz={d.confidence != null ? <Meter value={d.confidence} tone="coach" label="Model-reported confidence in this diagnosis" /> : undefined}>
                        How sure the model says it is about this one answer. Self-reported, not a measured accuracy.
                      </Signal>
                      <Signal label="Learner evidence" source="recorded"
                              value={<>{lc.misconception_count}<span className="ml-1.5 text-sm font-normal text-ink-2">occurrence{lc.misconception_count === 1 ? "" : "s"}</span></>}
                              viz={d.status === "confirmed" && d.misconception_id && lc.misconception_count > 0
                                ? <Recurrence misconceptionId={d.misconception_id} count={lc.misconception_count} /> : undefined}>
                        {d.status === "confirmed"
                          ? "Confirmed occurrences in your history, including this answer and earlier wrong check answers."
                          : "Nothing was recorded for this answer."}
                      </Signal>
                      <Signal label="Estimated mastery" source="BKT"
                              value={lc.concept_mastery == null ? "—" : established ? pct(lc.concept_mastery) : <span className="text-lg">Not enough evidence</span>}
                              viz={lc.concept_mastery == null ? undefined
                                : established ? <Meter value={lc.concept_mastery} tone={lc.mastery_state === "mastered" ? "ok" : "coach"} label="Estimated concept mastery" />
                                : est ? <Segments n={Math.min(est.n_observations, MIN_GRADED)} of={MIN_GRADED} label={`${est.n_observations} of ${MIN_GRADED} graded answers`} /> : undefined}>
                        {lc.concept_mastery == null ? "No concept was diagnosed."
                          : established ? "From your graded check answers on this concept. Uncalibrated parameters."
                          : `An estimate is shown from ${MIN_GRADED} graded check answers on this concept.`}
                      </Signal>
                    </div>
                  </>
                ) : (
                  <p className="prose-coach text-ink-2">{iv.blurb}</p>
                )}
              </Section>

              {/* Intervention */}
              <Section label="What the coach does next" right={<span className="font-mono text-2xs text-ink-3">deterministic policy</span>}>
                <div className="border-l-2 border-coach pl-4">
                  <h3 className="text-lg font-semibold tracking-tight text-coach-hi">{iv.label}</h3>
                  {iv.blurb && res.status !== "ungrounded" && <p className="mt-1 max-w-[62ch] text-base text-ink-2">{iv.blurb}</p>}
                  <dl className="mt-3 flex flex-wrap gap-x-8 gap-y-2 text-sm">
                    {res.intervention.reason && (
                      <div><dt className="text-xs text-ink-3">Policy reason</dt><dd className="font-mono text-xs text-ink">{res.intervention.reason}</dd></div>
                    )}
                    {res.intervention.target_concept_id && (
                      <div><dt className="text-xs text-ink-3">Target concept</dt><dd>{names.concept(res.intervention.target_concept_id)}</dd></div>
                    )}
                    <div>
                      <dt className="text-xs text-ink-3">Weak prerequisites</dt>
                      <dd>{lc.weak_prerequisites.length ? lc.weak_prerequisites.map(names.concept).join(", ") : "None"}</dd>
                    </div>
                  </dl>
                </div>
              </Section>

              {/* Explanation */}
              {res.explanation && (
                <Section label="Explanation" right={citations.length > 0 ? <span className="text-xs text-ink-3">grounded in your course material</span> : undefined}>
                  <div className="prose-coach">
                    {paragraphs(res.explanation.text).map((p, i) => (
                      <p key={i}>
                        {p.label && <span className="mb-0.5 block text-sm font-semibold text-coach-hi">{p.label}</span>}
                        <MathText text={p.body} />
                      </p>
                    ))}
                  </div>
                  {citations.length > 0 && (
                    <div className="mt-6">
                      <div className="eyebrow">Sources · {citations.length}</div>
                      <ol className="mt-2 divide-y divide-line border-y border-line">
                        {citations.map((g, i) => (
                          <li key={g.chunkId} className="py-2.5">
                            <Disclosure defaultOpen={i === 0} summary={
                              <span className="flex items-center gap-2.5 text-sm">
                                <span className="font-mono text-xs text-evidence">{i + 1}</span>
                                <FileText className="h-3.5 w-3.5 shrink-0 text-ink-3" aria-hidden />
                                <span className="truncate text-ink">{g.filename}</span>
                                <span className="shrink-0 text-ink-3">{pages(g.pageStart, g.pageEnd)}</span>
                                <span className="ml-auto shrink-0 text-xs text-ink-3">{g.quotes.length} quote{g.quotes.length === 1 ? "" : "s"}</span>
                              </span>}>
                              {g.quotes.length ? g.quotes.map((q, j) => (
                                <blockquote key={j} className="mt-1.5 max-w-[68ch] border-l-2 border-evidence-line pl-3 text-sm leading-relaxed text-ink-2 first:mt-0">“{q}”</blockquote>
                              )) : <p className="text-sm text-ink-3">Cited without a quote.</p>}
                            </Disclosure>
                          </li>
                        ))}
                      </ol>
                    </div>
                  )}
                </Section>
              )}

              {/* Check question */}
              {item && (
                <Section label="Check your understanding"
                         right={<span className="text-xs text-ink-3">{names.concept(item.concept_id)}{item.target_misconception_id ? " · targets this misconception" : ""}</span>}>
                  <p className="max-w-[68ch] text-md font-medium leading-relaxed"><MathText text={item.question} /></p>
                  {item.kind === "mcq" && item.options ? (
                    <div className="mt-4 space-y-2" role="radiogroup" aria-label="Answer options">
                      {item.options.map((o, i) => {
                        const on = subAnswer === o;
                        return (
                          <label key={o} className={`flex items-start gap-3 rounded-md border px-3.5 py-3 text-base transition focus-within:shadow-focus ${on ? "border-coach-line bg-coach-soft" : "border-line hover:border-line-strong hover:bg-surface-2"} ${sub ? "cursor-default" : "cursor-pointer"}`}>
                            <input type="radio" name="mcq" value={o} checked={on} disabled={!!sub} onChange={() => setSubAnswer(o)} className="sr-only" />
                            <span className={`mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-sm border font-mono text-2xs ${on ? "border-coach bg-coach text-white" : "border-line-strong text-ink-3"}`}>{String.fromCharCode(65 + i)}</span>
                            <span className={on ? "text-ink" : "text-ink-2"}><MathText text={o} /></span>
                          </label>
                        );
                      })}
                    </div>
                  ) : (
                    <textarea value={subAnswer} onChange={(e) => !sub && setSubAnswer(e.target.value.slice(0, 4000))} rows={4} readOnly={!!sub}
                              placeholder="Your answer (1–3 sentences)"
                              className="mt-4 block w-full resize-y rounded-md border border-line bg-surface-2 px-3 py-2.5 text-base leading-relaxed text-ink placeholder:text-ink-3 outline-none transition hover:border-line-strong focus:border-coach-line focus:shadow-focus" />
                  )}
                  {!sub && (
                    <div className="mt-4">
                      <Button onClick={() => submitAssessment(item.assessment_id)} disabled={subBusy || !subAnswer.trim()}>
                        {subBusy ? "Grading…" : subErr ? "Retry" : "Submit answer"}
                      </Button>
                    </div>
                  )}
                  {subErr && <div className="mt-3"><ErrorNote>{subErr}</ErrorNote></div>}
                  {sub && (
                    <div className="mt-5 animate-fade-in space-y-4 border-t border-line pt-5">
                      <div>
                        <Tag tone={VERDICT[sub.verdict]?.tone}>{VERDICT[sub.verdict]?.label ?? sub.verdict}</Tag>
                        <p className="prose-coach mt-2.5 text-base"><MathText text={sub.feedback} /></p>
                      </div>
                      <MasteryUpdate m={sub.mastery} conceptName={names.concept(sub.mastery.concept_id)} />
                      <p className="text-sm text-ink-2">
                        <span className="text-ink-3">Recommended next · </span>
                        <Link href="/practice" className="text-coach-hi underline-offset-4 hover:underline">{NEXT[sub.recommendation.type] ?? sub.recommendation.type}</Link>
                        {sub.recommendation.reason && <span className="text-ink-3"> ({sub.recommendation.reason})</span>}
                      </p>
                    </div>
                  )}
                </Section>
              )}
            </article>
          )}
        </div>

        {/* Context rail */}
        <aside className="space-y-6 lg:sticky lg:top-20">
          {(busy || res) && (
            <div className={`rounded-lg border border-line bg-surface-1 p-5 ${busy ? "hidden lg:block" : ""}`}>
              <h2 className="eyebrow mb-4">{busy ? "Processing" : "How this answer was produced"}</h2>
              {busy ? <PipelinePending withAnswer={!!answer.trim()} /> : res && <PipelineTrace trace={trace} traceId={res.trace_id} />}
            </div>
          )}
          <div className="rounded-lg border border-line bg-surface-1 p-5">
            <h2 className="eyebrow mb-4">What the coach knows about you</h2>
            <LearnerModel profile={profile} concept={names.concept} />
          </div>
        </aside>
      </div>
    </Shell>
  );
}
