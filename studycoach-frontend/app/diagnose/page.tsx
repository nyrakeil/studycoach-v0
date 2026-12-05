"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Shell } from "@/components/Shell";
import { Button, Card, Pill, Select, TextArea } from "@/components/UI";
import { supabase } from "@/lib/supabaseClient";
import { fetchJson } from "@/lib/api";
import {
  Clock,
  Flame,
  ShieldCheck,
  Sparkles,
  ChevronRight,
  ListChecks,
  Wand2,
} from "lucide-react";
import { DrillRenderer } from "@/components/DrillRenderer";

type AuditStep = {
  step: string;
  ms: number;
  path?: string | null;
  pattern_key?: string | null;
  frequency?: number | null;
};

type DiagnoseOut = {
  path: string;
  mistake_type: string;
  root_cause: string;
  corrected_reasoning: string;
  one_example: string;
  minimal_fix: string;
  checklist: string[];
  pattern_key: string;
  pattern_frequency: number;
  pattern_callout?: string | null;
  // null when llm_fallback is true: fallback results are never saved (A-002)
  attempt_id: string | null;
  memory_unit_id: string | null;
  drill?: any;
  audit: AuditStep[];
  lite_mode: boolean;
  exam_context: string;
  exam_trap?: string | null;
  llm_fallback?: boolean;
  fallback_reason?: string | null;
};

type AttemptRow = {
  id: string;
  question_text: string;
  mistake_type?: string | null;
  created_at: string;
};

const EXAM_OPTIONS = [
  { value: "none", label: "No exam context" },
  { value: "jee", label: "JEE (light)" },
  { value: "neet", label: "NEET (light)" },
  { value: "bitsat", label: "BITSAT (light)" },
  { value: "keam", label: "KEAM (light)" },
  { value: "general", label: "India exams (general)" },
];

function fmt(iso: string) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString();
}

function SoftDivider() {
  return (
    <div className="h-[1px] w-full bg-gradient-to-r from-transparent via-zinc-800/70 to-transparent" />
  );
}

function ToneCard({
  icon,
  title,
  subtitle,
  children,
}: {
  icon: React.ReactNode;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="rounded-3xl border border-zinc-900/70 bg-zinc-950/55 backdrop-blur shadow-[0_0_0_1px_rgba(255,255,255,0.04),0_30px_100px_rgba(0,0,0,0.65)]">
      <div className="flex items-start justify-between gap-4 px-6 pt-6">
        <div className="flex items-center gap-3">
          <span className="inline-flex h-9 w-9 items-center justify-center rounded-2xl border border-zinc-800/80 bg-zinc-900/50 shadow-[inset_0_1px_0_rgba(255,255,255,0.05)]">
            {icon}
          </span>
          <div>
            <div className="text-base font-semibold tracking-tight">{title}</div>
            {subtitle && (
              <div className="mt-1 text-sm text-zinc-400 leading-relaxed">
                {subtitle}
              </div>
            )}
          </div>
        </div>
      </div>
      <div className="px-6 pb-6 pt-5">{children}</div>
    </div>
  );
}

function NavChip({
  label,
  onClick,
  disabled,
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className={[
        "inline-flex items-center rounded-full border px-3 py-1 text-xs transition",
        "shadow-[inset_0_1px_0_rgba(255,255,255,0.05)]",
        disabled
          ? "border-zinc-900 bg-zinc-950/30 text-zinc-600 cursor-not-allowed"
          : "border-zinc-800/80 bg-zinc-900/60 text-zinc-200 hover:bg-zinc-800/60 hover:border-zinc-700",
      ].join(" ")}
    >
      {label}
    </button>
  );
}

function scrollToSection(id: string) {
  const el = document.getElementById(id);
  if (!el) return;

  // A tiny offset for sticky header so it doesn’t hide the title
  const y = el.getBoundingClientRect().top + window.scrollY - 92;
  window.scrollTo({ top: y, behavior: "smooth" });
}

export default function DiagnosePage() {
  const [userId, setUserId] = useState<string | null>(null);

  const [questionText, setQuestionText] = useState("If x + 5 = 12, what is x?");
  const [userAnswer, setUserAnswer] = useState("x = 12 + 5 = 17");
  const [correctAnswer, setCorrectAnswer] = useState("x = 7");

  const [liteMode, setLiteMode] = useState<boolean>(true);
  const [examContext, setExamContext] = useState<string>("jee");
  const [includeDrill, setIncludeDrill] = useState<boolean>(true);

  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [data, setData] = useState<DiagnoseOut | null>(null);

  const [timeline, setTimeline] = useState<AttemptRow[]>([]);
  const [showAudit, setShowAudit] = useState(false);

  useEffect(() => {
    const lm = localStorage.getItem("sc_lite_mode");
    const ec = localStorage.getItem("sc_exam_context");
    const id = localStorage.getItem("sc_include_drill");
    if (lm !== null) setLiteMode(lm === "true");
    if (ec) setExamContext(ec);
    if (id !== null) setIncludeDrill(id === "true");
  }, []);

  useEffect(() => {
    localStorage.setItem("sc_lite_mode", String(liteMode));
  }, [liteMode]);

  useEffect(() => {
    localStorage.setItem("sc_exam_context", examContext);
  }, [examContext]);

  useEffect(() => {
    localStorage.setItem("sc_include_drill", String(includeDrill));
  }, [includeDrill]);

  useEffect(() => {
    (async () => {
      // 1) Real session
      if (supabase) {
        const { data } = await supabase.auth.getSession();
        if (data.session) {
          setUserId(data.session.user.id);
          return;
        }
      }


      // 3) Otherwise -> login
      window.location.href = "/login";
    })();
  }, []);

  const totalMs = useMemo(() => {
    if (!data?.audit?.length) return null;
    const t = data.audit.find((s) => s.step === "total")?.ms;
    return typeof t === "number" ? t : null;
  }, [data]);

  async function refreshTimeline(uid: string) {
    try {
      const rows = await fetchJson<AttemptRow[]>(
        `/attempts?user_id=${encodeURIComponent(uid)}&limit=5`
      );
      setTimeline(rows ?? []);
    } catch {
      // optional
    }
  }

  async function run() {
    if (!userId) return;

    setLoading(true);
    setErr(null);
    setData(null);
    setShowAudit(false);

    try {
      const out = await fetchJson<DiagnoseOut>("/orchestrate/diagnose", {
        method: "POST",
        body: {
          user_id: userId,
          question_text: questionText,
          user_answer: userAnswer,
          correct_answer: correctAnswer || null,
          language_pref: "english",
          lite_mode: liteMode,
          exam_context: examContext,
          include_drill: includeDrill,
        },
      });

      setData(out);
      await refreshTimeline(userId);

      // After results show, auto scroll slightly into results area (feels polished)
      setTimeout(() => {
        const el = document.getElementById("results-top");
        if (el) {
          const y = el.getBoundingClientRect().top + window.scrollY - 92;
          window.scrollTo({ top: y, behavior: "smooth" });
        }
      }, 80);
    } catch (e: any) {
      setErr(e?.message ?? "Unknown error");
    } finally {
      setLoading(false);
    }
  }

  const isFallback = Boolean(data?.llm_fallback);
  const hasPattern = Boolean(data && !isFallback && data.pattern_frequency >= 3);
  const hasDrill = Boolean(data?.drill);
  const hasAudit = Boolean(data?.audit?.length);

  return (
    <Shell>
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* LEFT: INPUT + RESULTS */}
        <div className="lg:col-span-8 space-y-6">
          {/* HERO INPUT */}
          <ToneCard
            icon={<Sparkles className="h-4 w-4" />}
            title="Diagnose"
            subtitle="Paste a question, your attempt, and (optionally) the correct answer. We’ll detect your mistake pattern and generate a micro-drill."
          >
            {/* Badges row */}
            <div className="flex flex-wrap items-center gap-2">
              <Pill>
                <ShieldCheck className="h-3.5 w-3.5 mr-2" />
                Orchestrator
              </Pill>

              {totalMs !== null && (
                <Pill>
                  <Clock className="h-3.5 w-3.5 mr-2" />
                  {Math.round(totalMs)}ms
                </Pill>
              )}

              <Pill>{liteMode ? "Lite mode" : "Verbose mode"}</Pill>
              <Pill>Context: {examContext}</Pill>
              {includeDrill && <Pill>Micro-drill on</Pill>}
            </div>

            <div className="mt-5">
              <SoftDivider />
            </div>

            {/* Controls */}
            <div className="mt-5 grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <div className="text-xs text-zinc-400 mb-2">Exam context</div>
                <Select
                  value={examContext}
                  onChange={setExamContext}
                  options={EXAM_OPTIONS}
                />
              </div>

              <div className="rounded-3xl border border-zinc-900 bg-black/20 p-4">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <div className="text-sm font-medium text-zinc-100">
                      Output controls
                    </div>
                    <div className="mt-1 text-xs text-zinc-400">
                      Keep the demo clean, fast, and judge-friendly.
                    </div>
                  </div>
                  <Pill>Demo-ready</Pill>
                </div>

                <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <label className="flex items-center justify-between rounded-2xl border border-zinc-900 bg-zinc-950/40 px-4 py-3 text-sm text-zinc-200">
                    <span>Lite mode</span>
                    <input
                      type="checkbox"
                      checked={liteMode}
                      onChange={(e) => setLiteMode(e.target.checked)}
                      className="h-4 w-4 accent-zinc-50"
                    />
                  </label>

                  <label className="flex items-center justify-between rounded-2xl border border-zinc-900 bg-zinc-950/40 px-4 py-3 text-sm text-zinc-200">
                    <span>Include drill</span>
                    <input
                      type="checkbox"
                      checked={includeDrill}
                      onChange={(e) => setIncludeDrill(e.target.checked)}
                      className="h-4 w-4 accent-zinc-50"
                    />
                  </label>
                </div>
              </div>
            </div>

            {/* Inputs */}
            <div className="mt-5 space-y-4">
              <div>
                <div className="text-xs text-zinc-400 mb-2">Question</div>
                <TextArea value={questionText} onChange={setQuestionText} rows={4} />
              </div>

              <div>
                <div className="text-xs text-zinc-400 mb-2">Your answer</div>
                <TextArea value={userAnswer} onChange={setUserAnswer} rows={3} />
              </div>

              <div>
                <div className="text-xs text-zinc-400 mb-2">
                  Correct answer (optional, but better)
                </div>
                <TextArea value={correctAnswer} onChange={setCorrectAnswer} rows={2} />
              </div>

              {/* Actions */}
              <div className="flex flex-wrap items-center gap-3 pt-1">
                <Button onClick={run} disabled={loading || !userId}>
                  {loading ? "Running orchestrator..." : "Diagnose"}
                </Button>

                <Button
                  variant="ghost"
                  onClick={() => setShowAudit((v) => !v)}
                  disabled={!data?.audit?.length}
                >
                  {showAudit ? "Hide audit" : "Show audit"}
                </Button>

                <div className="text-xs text-zinc-500">
                  Tip: Keep drill on for the “instant value” moment.
                </div>
              </div>

              {err && (
                <div className="rounded-3xl border border-rose-900/40 bg-rose-950/20 p-4 text-sm text-rose-200">
                  {err}
                </div>
              )}
            </div>
          </ToneCard>

          {/* RESULTS */}
          {data && (
            <div className="space-y-6" id="results-top">
              {/* A-007: the AI diagnosis was unavailable; this is generic guidance, not a diagnosis */}
              {isFallback && (
                <div
                  role="alert"
                  className="rounded-3xl border border-amber-500/40 bg-amber-950/30 px-6 py-4 text-sm text-amber-100"
                >
                  <div className="font-semibold">AI diagnosis unavailable</div>
                  <div className="mt-1 text-amber-200/80">
                    The language model could not produce a diagnosis
                    {data?.fallback_reason ? ` (${data.fallback_reason})` : ""}. The text below is generic
                    guidance, not an analysis of your answer, and nothing was saved to your learning history.
                    Please try again in a moment.
                  </div>
                </div>
              )}
              {/* Pattern banner (only if repeated) */}
              {hasPattern && (
                <div className="relative overflow-hidden rounded-3xl border border-zinc-800 bg-zinc-950/70 px-6 py-5 shadow-[0_0_0_1px_rgba(255,255,255,0.04),0_30px_100px_rgba(0,0,0,0.6)]">
                  <div className="absolute inset-0 bg-[radial-gradient(circle_at_30%_30%,rgba(255,255,255,0.08),transparent_60%)]" />
                  <div className="relative">
                    <div className="flex flex-wrap items-center gap-2 text-sm">
                      <Flame className="h-4 w-4 text-zinc-200" />
                      <span className="font-semibold">
                        Pattern detected ({data.pattern_frequency}×)
                      </span>
                      <span className="text-zinc-400">— {data.pattern_key}</span>
                      <Pill>Auto-drill</Pill>
                    </div>
                    <div className="mt-2 text-sm text-zinc-200">
                      {data.pattern_callout ?? "We’ll kill it now."}
                    </div>
                  </div>
                </div>
              )}

              {/* ✅ Result Navigator (sticky chips) */}
              <div className="sticky top-[86px] z-20">
                <div className="rounded-3xl border border-zinc-900/70 bg-zinc-950/65 backdrop-blur px-4 py-3 shadow-[0_0_0_1px_rgba(255,255,255,0.04)]">
                  <div className="flex flex-wrap items-center gap-2">
                    <Pill>Jump</Pill>
                    <NavChip label="Diagnosis" onClick={() => scrollToSection("sec-diagnosis")} />
                    <NavChip label="Fix" onClick={() => scrollToSection("sec-fix")} />
                    <NavChip
                      label="Drill"
                      onClick={() => scrollToSection("sec-drill")}
                      disabled={!hasDrill}
                    />
                    <NavChip
                      label="Audit"
                      onClick={() => {
                        setShowAudit(true);
                        // wait for render if audit was hidden
                        setTimeout(() => scrollToSection("sec-audit"), 60);
                      }}
                      disabled={!hasAudit}
                    />
                    <div className="ml-auto text-xs text-zinc-500">
                      Smooth scroll
                    </div>
                  </div>
                </div>
              </div>

              {/* Diagnosis */}
              <div id="sec-diagnosis" className="scroll-mt-24">
                <Card
                  title="Diagnosis"
                  subtitle={`mistake_type: ${data.mistake_type}`}
                  right={<Pill>{data.path}</Pill>}
                >
                  <div className="grid gap-4">
                    <div className="rounded-3xl border border-zinc-900 bg-black/20 p-5">
                      <div className="text-xs text-zinc-400 mb-2">Root cause</div>
                      <div className="text-sm text-zinc-100 leading-relaxed">
                        {data.root_cause}
                      </div>
                    </div>

                    <div className="rounded-3xl border border-zinc-900 bg-black/20 p-5">
                      <div className="text-xs text-zinc-400 mb-2">Correct reasoning</div>
                      <div className="text-sm text-zinc-100 whitespace-pre-wrap leading-relaxed">
                        {data.corrected_reasoning}
                      </div>
                    </div>

                    <div className="rounded-3xl border border-zinc-900 bg-black/20 p-5">
                      <div className="text-xs text-zinc-400 mb-2">One example</div>
                      <div className="text-sm text-zinc-100 leading-relaxed">
                        {data.one_example}
                      </div>
                    </div>
                  </div>
                </Card>
              </div>

              {/* Minimal fix */}
              <div id="sec-fix" className="scroll-mt-24">
                <Card
                  title="Minimal fix"
                  subtitle="Do this next time — fast."
                  right={
                    <Pill>
                      <ListChecks className="h-3.5 w-3.5 mr-2" />
                      Checklist
                    </Pill>
                  }
                >
                  <div className="grid gap-4">
                    <div className="rounded-3xl border border-zinc-900 bg-black/20 p-5">
                      <div className="text-xs text-zinc-400 mb-2">The move</div>
                      <div className="text-sm text-zinc-100 leading-relaxed">
                        {data.minimal_fix}
                      </div>
                    </div>

                    <div className="rounded-3xl border border-zinc-900 bg-black/20 p-5">
                      <div className="text-xs text-zinc-400 mb-3">Checklist</div>
                      <ul className="space-y-2 text-sm text-zinc-200">
                        {(data.checklist ?? []).map((c, i) => (
                          <li key={i} className="flex gap-2">
                            <span className="text-zinc-500">•</span>
                            <span className="whitespace-pre-wrap">{c}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    {data.exam_trap && (
                      <div className="rounded-3xl border border-zinc-800 bg-zinc-950/70 p-5">
                        <div className="flex items-center justify-between gap-3">
                          <div className="text-sm font-semibold">Exam trap</div>
                          <Pill>{data.exam_context}</Pill>
                        </div>
                        <div className="mt-2 text-sm text-zinc-200 leading-relaxed">
                          {data.exam_trap}
                        </div>
                      </div>
                    )}
                  </div>
                </Card>
              </div>

              {/* Micro-drill */}
              {data.drill && (
                <div id="sec-drill" className="scroll-mt-24">
                  <div className="rounded-3xl border border-zinc-800 bg-zinc-950/60 p-1 shadow-[0_0_0_1px_rgba(255,255,255,0.04),0_30px_100px_rgba(0,0,0,0.55)]">
                    <div className="rounded-[22px] border border-zinc-900 bg-black/30 p-6">
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div>
                          <div className="text-base font-semibold">Micro-drill</div>
                          <div className="mt-1 text-sm text-zinc-400">
                            Two questions to kill the pattern — right now.
                          </div>
                        </div>

                        <div className="flex items-center gap-2">
                          <Pill>
                            <Wand2 className="h-3.5 w-3.5 mr-2" />
                            Auto-generated
                          </Pill>
                          <Link
                            href="/drill"
                            className="inline-flex items-center gap-2 rounded-2xl border border-zinc-800/80 bg-zinc-950/50 px-3 py-2 text-sm text-zinc-100 hover:bg-zinc-900/60 transition"
                          >
                            Full drill
                            <ChevronRight className="h-4 w-4" />
                          </Link>
                        </div>
                      </div>

                      <div className="mt-5">
                        <DrillRenderer drill={data.drill} variant="plain" />
                      </div>

                      <div className="mt-4 text-xs text-zinc-500">
                        Next polish: persist drill attempts + mastery score.
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {/* Audit (optional) */}
              {showAudit && data.audit?.length > 0 && (
                <div id="sec-audit" className="scroll-mt-24">
                  <Card title="Orchestrator audit" subtitle="Steps + timings (judge candy).">
                    <div className="space-y-2 text-sm">
                      {data.audit.map((s, i) => (
                        <div
                          key={i}
                          className="flex items-center justify-between rounded-2xl border border-zinc-900 bg-zinc-950 px-4 py-3"
                        >
                          <div className="text-zinc-200">
                            <span className="font-medium">{s.step}</span>
                            {s.path ? <span className="text-zinc-500"> • {s.path}</span> : null}
                            {s.pattern_key ? (
                              <span className="text-zinc-500"> • {s.pattern_key}</span>
                            ) : null}
                          </div>
                          <div className="text-zinc-400">{Math.round(s.ms)}ms</div>
                        </div>
                      ))}
                    </div>
                  </Card>
                </div>
              )}
            </div>
          )}
        </div>

        {/* RIGHT: STICKY SIDEBAR */}
        <div className="lg:col-span-4">
          <div className="space-y-6 lg:sticky lg:top-24">
            <Card title="Memory timeline" subtitle="Last 5 attempts (real product feel).">
              {!userId ? (
                <div className="text-sm text-zinc-500">Loading…</div>
              ) : timeline.length === 0 ? (
                <div className="text-sm text-zinc-500">
                  No attempts yet. Run Diagnose once.
                </div>
              ) : (
                <div className="space-y-3">
                  {timeline.map((t) => (
                    <div
                      key={t.id}
                      className="rounded-3xl border border-zinc-900 bg-black/20 p-4"
                    >
                      <div className="text-xs text-zinc-500">{fmt(t.created_at)}</div>
                      <div className="mt-2 text-sm text-zinc-200 line-clamp-3 leading-relaxed">
                        {t.question_text}
                      </div>
                      {t.mistake_type && (
                        <div className="mt-3">
                          <Pill>{t.mistake_type}</Pill>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card title="Quick actions" subtitle="Use these in demo.">
              <div className="grid gap-3">
                <Link
                  href="/patterns"
                  className="rounded-3xl border border-zinc-900 bg-black/20 px-5 py-4 text-sm text-zinc-200 hover:bg-zinc-900/40 transition"
                >
                  <div className="font-medium">Patterns</div>
                  <div className="mt-1 text-xs text-zinc-500">
                    Show recurring mistakes + frequency.
                  </div>
                </Link>

                <Link
                  href="/drill"
                  className="rounded-3xl border border-zinc-900 bg-black/20 px-5 py-4 text-sm text-zinc-200 hover:bg-zinc-900/40 transition"
                >
                  <div className="font-medium">Drill</div>
                  <div className="mt-1 text-xs text-zinc-500">
                    Generate focused practice instantly.
                  </div>
                </Link>

                <button
                  onClick={() => setShowAudit(true)}
                  className="text-left rounded-3xl border border-zinc-900 bg-black/20 px-5 py-4 text-sm text-zinc-200 hover:bg-zinc-900/40 transition"
                >
                  <div className="font-medium">Audit</div>
                  <div className="mt-1 text-xs text-zinc-500">
                    Proves multi-agent orchestration.
                  </div>
                </button>
              </div>

              <div className="mt-4 text-xs text-zinc-500">
                Demo flow: Diagnose → Pattern banner → Micro-drill → Audit.
              </div>
            </Card>
          </div>
        </div>
      </div>
    </Shell>
  );
}
