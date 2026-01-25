"use client";

import { useMemo, useState } from "react";
import { Button, Card, Input, Pill } from "@/components/UI";

type DrillQ = {
  question: string;
  expected_answer: string;
  rubric?: string;
};

type DrillPayload = {
  pattern_key?: string;
  drill?: { q1?: DrillQ; q2?: DrillQ };
  tips?: string[];
};

function norm(s: string) {
  return (s ?? "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/[“”]/g, '"')
    .replace(/[’]/g, "'");
}

function extractMcqLetter(s: string) {
  const t = norm(s);
  const m = t.match(/\b\(?([abcd])\)?\b/);
  return m ? m[1].toUpperCase() : null;
}

function looksLikeMcq(qText: string) {
  const t = qText ?? "";
  return /\(\s*A\s*\)|\bA\)/i.test(t) && /\(\s*B\s*\)|\bB\)/i.test(t);
}

function parseMcqOptions(question: string): { stem: string; options: { k: string; text: string }[] } | null {
  // Basic parser for patterns like: "... (A) 8 (B) 22 (C) -8 (D) 7"
  const q = (question ?? "").replace(/\s+/g, " ").trim();
  const has = /\(\s*A\s*\)|\bA\)/i.test(q) && /\(\s*D\s*\)|\bD\)/i.test(q);
  if (!has) return null;

  // Normalize "(A)" style
  const normalized = q
    .replace(/\bA\)/g, "(A)")
    .replace(/\bB\)/g, "(B)")
    .replace(/\bC\)/g, "(C)")
    .replace(/\bD\)/g, "(D)");

  const parts = normalized.split(/\((A|B|C|D)\)/).map((p) => p.trim()).filter(Boolean);
  // parts like: [stem, "A", optA, "B", optB, ...]
  if (parts.length < 9) return null;

  const stem = parts[0];
  const options: { k: string; text: string }[] = [];
  for (let i = 1; i < parts.length - 1; i += 2) {
    const k = parts[i];
    const text = parts[i + 1] ?? "";
    if (["A", "B", "C", "D"].includes(k)) options.push({ k, text: text.trim() });
  }
  if (options.length < 2) return null;

  return { stem, options };
}

function checkAnswer(user: string, expected: string, questionText: string) {
  const u = norm(user);
  const e = norm(expected);
  if (!u) return { ok: false, msg: "Enter an answer first." };

  const isMcq = looksLikeMcq(questionText) || looksLikeMcq(expected);
  if (isMcq) {
    const ul = extractMcqLetter(u);
    const el = extractMcqLetter(e);
    if (ul && el) return ul === el ? { ok: true, msg: "Correct" } : { ok: false, msg: "Not quite" };
  }

  const uNum = Number(u);
  const eNum = Number(e);
  const uIsNum = !Number.isNaN(uNum) && u.match(/^-?\d+(\.\d+)?$/);
  const eIsNum = !Number.isNaN(eNum) && e.match(/^-?\d+(\.\d+)?$/);
  if (uIsNum && eIsNum) {
    const same = Math.abs(uNum - eNum) < 1e-9;
    return same ? { ok: true, msg: "Correct" } : { ok: false, msg: `Not quite. You entered ${uNum}.` };
  }

  return u === e ? { ok: true, msg: "Correct" } : { ok: false, msg: "Not quite." };
}

function QuestionCard({ label, q }: { label: "Q1" | "Q2"; q: DrillQ }) {
  const [ans, setAns] = useState("");
  const [checked, setChecked] = useState<{ ok: boolean; msg: string } | null>(null);
  const [revealed, setRevealed] = useState(false);

  const mcq = useMemo(() => parseMcqOptions(q.question), [q.question]);
  const isMcq = Boolean(mcq) || looksLikeMcq(q.question);

  const onCheck = () => setChecked(checkAnswer(ans, q.expected_answer, q.question));
  const onReveal = () => setRevealed((v) => !v);

  const feedback = checked ? (
    <Pill tone={checked.ok ? "good" : "bad"}>
      {checked.ok ? "✓ " : "✕ "}
      {checked.msg}
    </Pill>
  ) : null;

  return (
    <div className="rounded-3xl border border-zinc-900/70 bg-zinc-950/40 p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2">
          <div className="text-xs text-zinc-400">{label}</div>
          <Pill>{isMcq ? "MCQ" : "Short answer"}</Pill>
        </div>
        {feedback}
      </div>

      {/* Question */}
      <div className="mt-3 text-sm leading-relaxed text-zinc-100">
        <div className="whitespace-pre-wrap">{mcq ? mcq.stem : q.question}</div>

        {/* Options */}
        {mcq && (
          <div className="mt-4 grid gap-2">
            {mcq.options.map((o) => {
              const active = extractMcqLetter(ans) === o.k;
              return (
                <button
                  key={o.k}
                  onClick={() => {
                    setAns(o.k);
                    setChecked(null);
                  }}
                  className={[
                    "w-full rounded-2xl border px-4 py-3 text-left text-sm transition",
                    active
                      ? "border-zinc-500 bg-zinc-900/70 text-zinc-50"
                      : "border-zinc-900 bg-black/20 text-zinc-200 hover:bg-zinc-900/40",
                  ].join(" ")}
                >
                  <span className="mr-3 inline-flex h-7 w-7 items-center justify-center rounded-xl border border-zinc-800 bg-zinc-950/60 text-xs">
                    {o.k}
                  </span>
                  <span className="whitespace-pre-wrap">{o.text}</span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Answer input (still shown for non-MCQ; for MCQ it's optional but useful) */}
      <div className="mt-4">
        <Input
          value={ans}
          onChange={(v) => {
            setAns(v);
            setChecked(null);
          }}
          placeholder={isMcq ? "Pick an option above, or type A/B/C/D…" : "Your answer…"}
        />
      </div>

      {/* Actions */}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button onClick={onCheck} disabled={!ans.trim()}>
          Check
        </Button>
        <Button variant="ghost" onClick={onReveal}>
          {revealed ? "Hide solution" : "Reveal solution"}
        </Button>
      </div>

      {/* Reveal */}
      {revealed && (
        <div className="mt-4 rounded-2xl border border-zinc-900 bg-black/25 p-4">
          <div className="flex items-center justify-between">
            <div className="text-xs text-zinc-400">Solution</div>
            <Pill>{q.expected_answer}</Pill>
          </div>

          {q.rubric && (
            <div className="mt-3">
              <div className="text-xs text-zinc-400 mb-1">Rubric</div>
              <div className="text-sm text-zinc-100 whitespace-pre-wrap">{q.rubric}</div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function DrillRenderer({
  drill,
  variant = "card",
  title = "Your drill",
  subtitle = "2 questions to kill the pattern.",
}: {
  drill: DrillPayload;
  variant?: "card" | "plain";
  title?: string;
  subtitle?: string;
}) {
  const payload = drill ?? {};
  const patternKey = payload.pattern_key ?? (payload as any)?.["pattern_key"];
  const q1 = payload.drill?.q1;
  const q2 = payload.drill?.q2;
  const tips = Array.isArray(payload.tips) ? payload.tips : [];

  const body = useMemo(() => {
    if (!q1 || !q2) {
      return <div className="text-sm text-zinc-400">No drill questions found (unexpected payload shape).</div>;
    }

    return (
      <div className="space-y-4">
        {tips.length > 0 && (
          <div className="rounded-3xl border border-zinc-900/70 bg-black/20 p-5">
            <div className="flex items-center justify-between gap-3">
              <div className="text-sm font-semibold">Quick tips</div>
              {patternKey && <Pill>{patternKey}</Pill>}
            </div>
            <ul className="mt-3 space-y-2 text-sm text-zinc-200">
              {tips.map((t, i) => (
                <li key={i} className="flex gap-2">
                  <span className="text-zinc-500">•</span>
                  <span className="whitespace-pre-wrap">{t}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="grid gap-4 md:grid-cols-2">
          <QuestionCard label="Q1" q={q1} />
          <QuestionCard label="Q2" q={q2} />
        </div>
      </div>
    );
  }, [patternKey, q1, q2, tips]);

  if (variant === "plain") return body;

  return (
    <Card title={title} subtitle={subtitle} right={patternKey ? <Pill>{patternKey}</Pill> : undefined}>
      {body}
    </Card>
  );
}
