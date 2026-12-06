"use client";

// Owner: A (A-031). The learn workflow: question + answer -> POST /api/v1/learn
// (grounded diagnosis, state-dependent intervention, cited explanation, assessment),
// then answer the assessment through B's submissions endpoint (BKT update).
// Everything shown comes from the API response; nothing is computed or invented here.
import Link from "next/link";
import { useEffect, useState } from "react";
import { Shell } from "@/components/Shell";
import { Button, Card, Pill, Select, TextArea } from "@/components/UI";
import { MasteryChange } from "@/components/practice/MasteryChange";
import { ApiError, fetchJson } from "@/lib/api";
import { getSessionUserId, redirectToLogin } from "@/lib/auth";
import type { components } from "@/lib/api-types";

type S = components["schemas"];
type LearnResponse = S["LearnResponse"];
type SubmissionResult = S["SubmissionResult"];

// Courses with reviewed taxonomies. There is no course-list endpoint yet; the API returns 404 for unknown ids.
const COURSES = [{ value: "llm", label: "Introduction to LLMs" }];

const INTERVENTION: Record<string, string> = {
  explain_and_check: "Explain and check",
  targeted_contrast: "Targeted contrast (recurring misconception)",
  prerequisite_remediation: "Review a weak prerequisite first",
  advance: "Advance (concept mastered)",
  clarify: "Clarify the question",
  general_feedback: "General feedback",
  ungrounded: "No course evidence",
  error: "Error",
};

const DIAGNOSIS: Record<string, { label: string; tone: "good" | "bad" | "default" }> = {
  confirmed: { label: "Misconception confirmed", tone: "bad" },
  no_error: { label: "No error found", tone: "good" },
  low_confidence: { label: "Low confidence (not recorded)", tone: "default" },
  unclassified: { label: "Unclassified (not recorded)", tone: "default" },
};

function newKey(): string {
  return crypto.randomUUID();
}

function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 429) return "Too many requests. Wait a moment and try again.";
    if (e.code === "request_in_progress") return "This request is still being processed. Retry in a few seconds.";
    const retry = e.status >= 500 ? " You can retry: the same request is reused, nothing is double-counted." : "";
    return `${e.message}${retry}${e.requestId ? ` (request ${e.requestId})` : ""}`;
  }
  return "Something went wrong. Check your connection and try again.";
}

const pct = (p: number) => `${Math.round(p * 100)}%`;

export default function LearnPage() {
  const [ready, setReady] = useState(false);
  const [course, setCourse] = useState(COURSES[0].value);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [key, setKey] = useState<string | null>(null); // one key per action, reused on retry
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [res, setRes] = useState<LearnResponse | null>(null);

  const [subAnswer, setSubAnswer] = useState("");
  const [subKey, setSubKey] = useState<string>("");
  const [subBusy, setSubBusy] = useState(false);
  const [subErr, setSubErr] = useState<string | null>(null);
  const [sub, setSub] = useState<SubmissionResult | null>(null);

  useEffect(() => {
    (async () => {
      if (!(await getSessionUserId())) return redirectToLogin();
      setReady(true);
    })();
  }, []);

  // Editing the request starts a new action (new key); retrying an unchanged one reuses the key.
  function edit(setter: (v: string) => void) {
    return (v: string) => {
      setter(v.slice(0, 4000));
      setKey(null);
    };
  }

  async function submitLearn() {
    if (busy || !question.trim()) return;
    const k = key ?? newKey();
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
      setSubKey(newKey());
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

  if (!ready) return null;
  const d = res?.diagnosis;
  const item = res?.assessment ?? null;

  return (
    <Shell>
      <div className="space-y-6">
        <div>
          <div className="text-2xl font-semibold">Learn</div>
          <div className="text-sm text-zinc-400">
            Ask a question about your course and give your answer. The coach checks it against your uploaded material,
            remembers confirmed misconceptions, and adapts the next step to your history.
          </div>
        </div>

        <Card title="Your question and answer">
          <div className="space-y-3">
            <Select value={course} onChange={(v) => { setCourse(v); setKey(null); }} options={COURSES} />
            <TextArea value={question} onChange={edit(setQuestion)} rows={2}
                      placeholder="Question, e.g. Why is QKᵀ divided by √d_k in attention?" />
            <TextArea value={answer} onChange={edit(setAnswer)} rows={4}
                      placeholder="Your answer (optional: leave empty to just ask)" />
            <div className="flex items-center gap-3">
              <Button onClick={submitLearn} disabled={busy || !question.trim()}>
                {busy ? "Checking against your material…" : err && key ? "Retry" : "Submit"}
              </Button>
              {res && <Button variant="ghost" onClick={startOver}>New answer</Button>}
              <span className="text-xs text-zinc-500">
                No course material yet? <Link href="/knowledge" className="underline">Upload PDFs</Link>
              </span>
            </div>
            {busy && <p className="text-xs text-zinc-500">Retrieval, diagnosis, explanation and a check question: this can take 10–30 s.</p>}
            {err && <p className="text-sm text-rose-300" role="alert">{err}</p>}
          </div>
        </Card>

        {res && (
          <>
            <Card title="Grounding" right={<Pill tone={res.grounding.status === "ungrounded" ? "bad" : "good"}>{res.grounding.status.replace("_", " ")}</Pill>}>
              <p className="text-sm text-zinc-300">
                {res.grounding.chunk_count} passage(s) retrieved from your material
                {res.grounding.top_score != null && <> · top similarity {res.grounding.top_score.toFixed(2)}</>}.
                {res.status === "ungrounded" && " Nothing in your uploaded material supports an answer, so the coach does not diagnose or record anything."}
              </p>
            </Card>

            {d?.status && (
              <Card title="Diagnosis" right={<Pill tone={DIAGNOSIS[d.status]?.tone}>{DIAGNOSIS[d.status]?.label ?? d.status}</Pill>}>
                <div className="space-y-1 text-sm">
                  {d.concept_id && <div>Concept: <span className="font-mono">{d.concept_id}</span></div>}
                  {d.misconception_id && <div>Misconception: <span className="font-mono">{d.misconception_id}</span></div>}
                  {d.confidence != null && <div className="text-zinc-400">Confidence {pct(d.confidence)}</div>}
                  {d.rationale && <p className="pt-1 text-zinc-300">{d.rationale}</p>}
                </div>
              </Card>
            )}

            <Card title="What the coach did next" right={<Pill>{INTERVENTION[res.intervention.type] ?? res.intervention.type}</Pill>}>
              <p className="text-sm text-zinc-300">{res.intervention.reason}</p>
              <div className="mt-3 grid gap-2 text-xs text-zinc-400 md:grid-cols-3">
                <div>Times this misconception was recorded: <span className="text-zinc-100">{res.learner_context.misconception_count}</span></div>
                <div>Concept mastery: <span className="text-zinc-100">{res.learner_context.concept_mastery == null ? "not enough evidence" : pct(res.learner_context.concept_mastery)}</span></div>
                <div>Weak prerequisites: <span className="text-zinc-100">{res.learner_context.weak_prerequisites.length ? res.learner_context.weak_prerequisites.join(", ") : "none"}</span></div>
              </div>
            </Card>

            {res.explanation && (
              <Card title="Explanation" subtitle="Grounded in your course material">
                <p className="whitespace-pre-wrap text-sm leading-relaxed text-zinc-200">{res.explanation.text}</p>
                {res.explanation.citations.length > 0 && (
                  <ol className="mt-3 list-decimal space-y-1 pl-5 text-xs text-zinc-400">
                    {res.explanation.citations.map((c) => (
                      <li key={c.chunk_id}>
                        {c.filename} p.{c.page_start}{c.page_end !== c.page_start ? `–${c.page_end}` : ""}
                        {c.quote && <span className="text-zinc-500"> · “{c.quote}”</span>}
                      </li>
                    ))}
                  </ol>
                )}
              </Card>
            )}

            {item && (
              <Card title="Check your understanding" subtitle={`Concept: ${item.concept_id}${item.target_misconception_id ? " · targets this misconception" : ""}`}>
                <p className="whitespace-pre-wrap text-sm leading-relaxed">{item.question}</p>
                {item.kind === "mcq" && item.options ? (
                  <div className="mt-4 space-y-2">
                    {item.options.map((o) => (
                      <label key={o} className="flex cursor-pointer items-start gap-3 rounded-2xl border border-zinc-800/80 p-3 text-sm">
                        <input type="radio" name="mcq" value={o} checked={subAnswer === o} disabled={!!sub}
                               onChange={() => setSubAnswer(o)} className="mt-1" />
                        <span>{o}</span>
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
                      {subBusy ? "Grading…" : "Submit answer"}
                    </Button>
                  </div>
                )}
                {subErr && <p className="mt-3 text-sm text-rose-300" role="alert">{subErr}</p>}
                {sub && (
                  <div className="mt-4 space-y-3">
                    <div className="flex items-center gap-2">
                      <Pill tone={sub.verdict === "correct" ? "good" : sub.verdict === "incorrect" ? "bad" : "default"}>
                        {sub.verdict.replace("_", " ")}
                      </Pill>
                    </div>
                    <p className="whitespace-pre-wrap text-sm text-zinc-200">{sub.feedback}</p>
                    <MasteryChange m={sub.mastery} />
                  </div>
                )}
              </Card>
            )}

            <div className="flex flex-wrap gap-3 text-sm">
              <Link href={`/inspector?trace=${res.trace_id}`} className="underline">Inspect this run (trace)</Link>
              <Link href="/profile" className="underline">Open your profile</Link>
            </div>
          </>
        )}
      </div>
    </Shell>
  );
}
