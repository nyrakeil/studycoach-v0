// Owner: B (B-032)
"use client";

import { useCallback, useEffect, useState } from "react";
import { Shell } from "@/components/Shell";
import { Button, Card, Pill, TextArea } from "@/components/UI";
import {
  api, COURSE_ID, errorText, type AssessmentPublic, type PracticeNext, type SubmissionResult,
} from "@/components/knowledge/client";
import { MasteryChange } from "@/components/practice/MasteryChange";

const VERDICT: Record<string, { label: string; tone: "good" | "bad" | "default" }> = {
  correct: { label: "Correct", tone: "good" },
  partially_correct: { label: "Partially correct", tone: "default" },
  incorrect: { label: "Incorrect", tone: "bad" },
};

function newKey(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) =>
        (Number(c) ^ (Math.random() * 16) >> (Number(c) / 4)).toString(16));
}

export default function PracticePage() {
  const [next, setNext] = useState<PracticeNext | null>(null);
  const [answer, setAnswer] = useState("");
  const [key, setKey] = useState<string>("");
  const [result, setResult] = useState<SubmissionResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setResult(null);
    setAnswer("");
    try {
      const n = await api<PracticeNext>(`/api/v1/practice/next?course_id=${COURSE_ID}`);
      setNext(n);
      setKey(newKey()); // one idempotency key per item: retries and double clicks reuse it
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function submit(item: AssessmentPublic) {
    if (submitting || !answer.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      const r = await api<SubmissionResult>(`/api/v1/assessments/${item.assessment_id}/submissions`, {
        method: "POST",
        json: { answer, idempotency_key: key },
      });
      setResult(r);
    } catch (e) {
      setError(errorText(e)); // nothing was stored on failure; the same key is reused on retry
    } finally {
      setSubmitting(false);
    }
  }

  const item = next?.assessment ?? null;
  const rec = result?.recommendation ?? next?.recommendation;

  return (
    <Shell>
      <div className="space-y-6">
        {rec && (
          <Card title="Recommendation" right={<Pill>{rec.type.replace("_", " ")}</Pill>}>
            <p className="text-sm text-zinc-300">{rec.reason}</p>
            {rec.target_concept_id && <p className="mt-1 text-xs text-zinc-500">Concept: {rec.target_concept_id}</p>}
          </Card>
        )}

        {loading && <p className="text-sm text-zinc-400">Preparing a practice item…</p>}
        {error && <p className="text-sm text-rose-300" role="alert">{error}</p>}

        {!loading && next && !item && (
          <Card title="No practice item">
            <p className="text-sm text-zinc-400">
              Practice items are generated only from your uploaded course material. Upload PDFs in the knowledge base, then try again.
            </p>
            <div className="mt-4"><Button variant="ghost" onClick={load}>Try again</Button></div>
          </Card>
        )}

        {item && (
          <Card title="Practice" subtitle={`Concept: ${item.concept_id}${item.target_misconception_id ? " · targeted" : ""}`}>
            <p className="whitespace-pre-wrap text-sm leading-relaxed">{item.question}</p>
            {item.kind === "mcq" && item.options ? (
              <div className="mt-4 space-y-2">
                {item.options.map((o) => (
                  <label key={o} className="flex cursor-pointer items-start gap-3 rounded-2xl border border-zinc-800/80 p-3 text-sm">
                    <input type="radio" name="mcq" value={o} checked={answer === o} disabled={!!result}
                           onChange={() => setAnswer(o)} className="mt-1" />
                    <span>{o}</span>
                  </label>
                ))}
              </div>
            ) : (
              <div className="mt-4">
                <TextArea value={answer} onChange={(v) => !result && setAnswer(v.slice(0, 4000))} rows={5}
                          placeholder="Your answer (1–3 sentences)" />
              </div>
            )}
            {item.source_refs && item.source_refs.length > 0 && (
              <p className="mt-3 text-xs text-zinc-500">
                Sources: {item.source_refs.map((s) => `${s.filename} p.${s.page_start}${s.page_end !== s.page_start ? `–${s.page_end}` : ""}`).join("; ")}
              </p>
            )}
            {!result && (
              <div className="mt-4">
                <Button onClick={() => submit(item)} disabled={submitting || !answer.trim()}>
                  {submitting ? "Grading…" : "Submit answer"}
                </Button>
              </div>
            )}
          </Card>
        )}

        {result && (
          <Card title="Result" right={<Pill tone={VERDICT[result.verdict]?.tone}>{VERDICT[result.verdict]?.label ?? result.verdict}</Pill>}>
            <p className="whitespace-pre-wrap text-sm text-zinc-200">{result.feedback}</p>
            {result.criteria_met && result.criteria_met.length > 0 && (
              <ul className="mt-3 list-disc pl-5 text-sm text-zinc-300">
                {result.criteria_met.map((c) => <li key={c}>{c}</li>)}
              </ul>
            )}
            <div className="mt-4"><MasteryChange m={result.mastery} /></div>
            <div className="mt-4"><Button onClick={load}>Next item</Button></div>
          </Card>
        )}
      </div>
    </Shell>
  );
}
