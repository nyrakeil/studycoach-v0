"use client";

import { useEffect, useMemo, useState } from "react";
import { Shell } from "@/components/Shell";
import { Button, Card, Select, Pill, Input } from "@/components/UI";
import { DrillRenderer } from "@/components/DrillRenderer";
import { supabase } from "@/lib/supabaseClient";
import { fetchJson } from "@/lib/api";

const EXAM_OPTIONS = [
  { value: "none", label: "No exam context" },
  { value: "jee", label: "JEE (light)" },
  { value: "neet", label: "NEET (light)" },
  { value: "bitsat", label: "BITSAT (light)" },
  { value: "keam", label: "KEAM (light)" },
  { value: "general", label: "India exams (general)" },
];

type PatternRow = {
  memory_unit_id: string;
  pattern_key: string;
  summary: string | null;
  frequency: number;
  last_seen: string | null;
  metadata: Record<string, any>;
};

const DEMO_KEY = "sc_demo_user_id";

function isUuid(v: string | null): v is string {
  if (!v) return false;
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(
    v.trim()
  );
}

function getDemoUserId(): string | null {
  try {
    const raw = localStorage.getItem(DEMO_KEY);
    if (raw && !isUuid(raw)) {
      localStorage.removeItem(DEMO_KEY);
      return null;
    }
    return isUuid(raw) ? raw.trim() : null;
  } catch {
    return null;
  }
}

function fmtTime(iso: string | null) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString();
}

export default function DrillPage() {
  const [userId, setUserId] = useState<string | null>(null);

  const [patterns, setPatterns] = useState<PatternRow[]>([]);
  const [patternsLoading, setPatternsLoading] = useState(false);

  const [selectedPatternKey, setSelectedPatternKey] = useState<string>("");
  const [liteMode, setLiteMode] = useState(true);
  const [examContext, setExamContext] = useState("jee");

  // Advanced (hidden by default)
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [manualPatternKey, setManualPatternKey] = useState("");

  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [out, setOut] = useState<any>(null);

  // Auth gate (Supabase session OR demo UUID)
  useEffect(() => {
    (async () => {
      if (supabase) {
        const { data } = await supabase.auth.getSession();
        if (data.session) {
          setUserId(data.session.user.id);
          return;
        }
      }

      const demo = getDemoUserId();
      if (demo) {
        setUserId(demo);
        return;
      }

      window.location.href = "/login";
    })();
  }, []);

  // Load patterns for this user
  useEffect(() => {
    (async () => {
      if (!userId) return;

      setPatternsLoading(true);
      setErr(null);

      try {
        const res = await fetchJson<PatternRow[]>(
          `/me/patterns?user_id=${encodeURIComponent(userId)}&limit=20`
        );
        setPatterns(res ?? []);

        // Auto-select the top pattern (highest frequency / most recent, backend already sorts)
        if ((res ?? []).length > 0) {
          setSelectedPatternKey(res[0].pattern_key);
        }
      } catch (e: any) {
        setErr(e?.message ?? "Failed to load patterns.");
      } finally {
        setPatternsLoading(false);
      }
    })();
  }, [userId]);

  const patternOptions = useMemo(() => {
    if (!patterns || patterns.length === 0) return [];
    return patterns.map((p) => ({
      value: p.pattern_key,
      label: `${p.pattern_key}  ·  ${p.frequency}×`,
    }));
  }, [patterns]);

  const selectedPattern = useMemo(() => {
    const key = selectedPatternKey.trim();
    if (!key) return null;
    return patterns.find((p) => p.pattern_key === key) ?? null;
  }, [patterns, selectedPatternKey]);

  const effectivePatternKey = useMemo(() => {
    const manual = manualPatternKey.trim();
    if (showAdvanced && manual) return manual;
    return selectedPatternKey.trim();
  }, [manualPatternKey, selectedPatternKey, showAdvanced]);

  async function onGenerate() {
    if (!userId) return;

    setErr(null);
    setOut(null);

    const normalized = effectivePatternKey.trim();
    if (!normalized) {
      setErr("Pick a pattern first.");
      return;
    }

    // Safety: ensure selected pattern exists unless advanced manual override
    if (!showAdvanced) {
      const exists = patterns.some((p) => p.pattern_key === normalized);
      if (!exists) {
        setErr("That pattern doesn’t exist for this user yet. Diagnose a few attempts first.");
        return;
      }
    }

    try {
      setLoading(true);

      const res = await fetchJson<any>("/orchestrate/drill", {
        method: "POST",
        body: {
          user_id: userId,
          pattern_key: normalized,
          language_pref: "english",
          lite_mode: liteMode,
          exam_context: examContext,
        },
      });

      setOut(res);
    } catch (e: any) {
      setErr(e?.message ?? "Failed to generate drill.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <Shell>
      <div className="flex items-center justify-between gap-3">
        <div>
          <div className="text-2xl font-semibold">Drill</div>
          <div className="mt-1 text-sm text-zinc-400">
            Pattern-aware micro-drills based on your past mistakes.
          </div>
        </div>
        <Pill>Pattern-aware</Pill>
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        {/* Generate drill card */}
        <Card
          title="Generate drill"
          subtitle={
            patternsLoading
              ? "Loading patterns…"
              : patterns.length === 0
              ? "No patterns yet. Run Diagnose a few times first."
              : "Pick a pattern, set context, then generate."
          }
          right={
            <Button onClick={onGenerate} disabled={loading || !userId || patterns.length === 0}>
              {loading ? "Generating…" : "Generate drill"}
            </Button>
          }
        >
          <div className="space-y-4">
            {/* Exam context */}
            <div>
              <div className="mb-2 text-xs text-zinc-400">Exam context</div>
              <Select value={examContext} onChange={setExamContext} options={EXAM_OPTIONS} />
            </div>

            {/* Lite mode */}
            <div className="flex items-center justify-between rounded-3xl border border-zinc-900 bg-black/20 p-4">
              <div>
                <div className="text-sm font-medium">Lite mode</div>
                <div className="mt-1 text-xs text-zinc-400">
                  Less verbose output (faster + demo-friendly).
                </div>
              </div>
              <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-zinc-200">
                <input
                  type="checkbox"
                  checked={liteMode}
                  onChange={(e) => setLiteMode(e.target.checked)}
                  className="h-4 w-4 rounded border border-zinc-700 bg-zinc-950"
                />
                On
              </label>
            </div>

            {/* Pattern dropdown */}
            <div>
              <div className="mb-2 text-xs text-zinc-400">Pattern</div>
              {patterns.length === 0 ? (
                <div className="rounded-3xl border border-zinc-900 bg-black/20 p-4 text-sm text-zinc-400">
                  No patterns yet. Go to <span className="text-zinc-200">Diagnose</span>, submit a few
                  attempts, then come back.
                </div>
              ) : (
                <Select
                  value={selectedPatternKey}
                  onChange={setSelectedPatternKey}
                  options={patternOptions}
                />
              )}
            </div>

            {/* Pattern preview */}
            {selectedPattern && (
              <div className="rounded-3xl border border-zinc-900 bg-black/20 p-5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="text-sm font-semibold">Pattern preview</div>
                    <div className="mt-1 text-xs text-zinc-400">
                      Frequency, last seen, and summary.
                    </div>
                  </div>
                  <Pill>{selectedPattern.pattern_key}</Pill>
                </div>

                <div className="mt-4 grid gap-3 md:grid-cols-3">
                  <div className="rounded-2xl border border-zinc-900 bg-black/30 p-4">
                    <div className="text-xs text-zinc-400">Frequency</div>
                    <div className="mt-1 text-lg font-semibold">{selectedPattern.frequency}×</div>
                  </div>
                  <div className="rounded-2xl border border-zinc-900 bg-black/30 p-4 md:col-span-2">
                    <div className="text-xs text-zinc-400">Last seen</div>
                    <div className="mt-1 text-sm text-zinc-200">{fmtTime(selectedPattern.last_seen)}</div>
                  </div>
                </div>

                <div className="mt-3 rounded-2xl border border-zinc-900 bg-black/30 p-4">
                  <div className="text-xs text-zinc-400">Summary</div>
                  <div className="mt-1 text-sm text-zinc-200 whitespace-pre-wrap">
                    {selectedPattern.summary || "—"}
                  </div>
                </div>
              </div>
            )}

            {/* Advanced toggle (keeps manual override but hidden) */}
            <div className="pt-1">
              <button
                onClick={() => setShowAdvanced((v) => !v)}
                className="text-xs text-zinc-400 hover:text-zinc-200"
              >
                {showAdvanced ? "Hide advanced" : "Show advanced"}
              </button>

              {showAdvanced && (
                <div className="mt-3 rounded-3xl border border-zinc-900 bg-black/20 p-4">
                  <div className="text-xs text-zinc-400">
                    Manual pattern override (only if you know what you’re doing)
                  </div>
                  <div className="mt-2">
                    <Input
                      value={manualPatternKey}
                      onChange={setManualPatternKey}
                      placeholder="e.g., algebra_error"
                    />
                  </div>
                </div>
              )}
            </div>

            {err && (
              <div className="rounded-3xl border border-rose-900/40 bg-rose-950/20 p-4 text-sm text-rose-200">
                {err}
              </div>
            )}
          </div>
        </Card>

        {/* Your drill card */}
        <div className="space-y-4">
          {out ? (
            <DrillRenderer drill={out} />
          ) : (
            <Card
              title="Your drill"
              subtitle="Generate a drill and it will show up here."
              right={<Pill>Ready</Pill>}
            >
              <div className="text-sm text-zinc-400">
                This is where Q1/Q2 will render as human cards (not JSON). Your answers are checked
                client-side, and you can reveal the rubric anytime.
              </div>
              <div className="mt-3 text-xs text-zinc-500">
                Phase D+ polish later: per-question scoring + “save drill attempt”.
              </div>
            </Card>
          )}
        </div>
      </div>
    </Shell>
  );
}