"use client";

// A-033: execution inspector. Lists the signed-in user's own traces
// (GET /api/v1/traces) and shows the steps of one (GET /api/v1/traces/{id}).
// Step data is sanitised server-side (no prompts or student text, D-030).
import { useCallback, useEffect, useState } from "react";
import { Shell } from "@/components/Shell";
import { Card, Pill } from "@/components/UI";
import { ApiError, fetchJson } from "@/lib/api";
import { getSessionUserId, redirectToLogin } from "@/lib/auth";
import type { components } from "@/lib/api-types";

type TraceSummary = components["schemas"]["TraceSummary"];
type TraceDetail = components["schemas"]["TraceDetail"];
type TraceStatus = TraceSummary["status"];

const STATUS_LABEL: Record<string, string> = {
  completed: "Completed",
  ungrounded: "Ungrounded: no course evidence",
  clarify: "Asked to clarify",
  failed: "Failed",
};

function StatusPill({ status }: { status: TraceStatus }) {
  if (!status) return <Pill>Incomplete</Pill>;
  const tone = status === "completed" ? "good" : status === "failed" ? "bad" : "default";
  return <Pill tone={tone}>{STATUS_LABEL[status] ?? status}</Pill>;
}

function ms(v: number | null | undefined): string {
  return v === null || v === undefined ? "—" : `${v} ms`;
}

function errorText(e: unknown, fallback: string): string {
  if (e instanceof ApiError) return e.requestId ? `${e.message} (request ${e.requestId})` : e.message;
  return fallback;
}

export default function InspectorPage() {
  const [ready, setReady] = useState(false);
  const [traces, setTraces] = useState<TraceSummary[] | null>(null);
  const [selected, setSelected] = useState<TraceDetail | null>(null);
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      if (!(await getSessionUserId())) return redirectToLogin();
      setReady(true);
      try {
        setTraces((await fetchJson<TraceSummary[]>("/api/v1/traces?limit=50")) ?? []);
        // Deep link from the learn page / profile: /inspector?trace=<id>
        const linked = new URLSearchParams(window.location.search).get("trace");
        if (linked) open(linked);
      } catch (e) {
        setErr(errorText(e, "Failed to load traces"));
      }
    })();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const open = useCallback(async (id: string) => {
    setErr(null);
    setLoadingId(id);
    try {
      setSelected(await fetchJson<TraceDetail>(`/api/v1/traces/${encodeURIComponent(id)}`));
    } catch (e) {
      setSelected(null);
      setErr(errorText(e, "Failed to load trace"));
    } finally {
      setLoadingId(null);
    }
  }, []);

  if (!ready) return null;

  return (
    <Shell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-2xl font-semibold">Execution inspector</div>
            <div className="text-sm text-zinc-400">
              Every decision the coach made for your requests, step by step.
            </div>
          </div>
          <Pill>Your traces only</Pill>
        </div>

        {err && <div className="text-sm text-rose-300">{err}</div>}

        <div className="grid gap-6 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <Card title="Recent runs">
            {traces === null ? (
              <div className="text-sm text-zinc-400" role="status">{err ? "Could not load runs." : "Loading runs…"}</div>
            ) : traces.length === 0 ? (
              <div className="text-sm text-zinc-500">No runs yet. Submit an answer on the Learn page to create one.</div>
            ) : (
              <ul className="space-y-2">
                {traces.map((t) => (
                  <li key={t.trace_id}>
                    <button
                      onClick={() => open(t.trace_id)}
                      className={[
                        "w-full rounded-2xl border px-4 py-3 text-left transition",
                        selected?.trace_id === t.trace_id
                          ? "border-zinc-600 bg-zinc-900"
                          : "border-zinc-900 bg-zinc-950 hover:bg-zinc-900/60",
                      ].join(" ")}
                    >
                      <div className="flex items-center justify-between gap-3">
                        <span className="text-sm font-semibold">{t.workflow}</span>
                        <StatusPill status={t.status} />
                      </div>
                      <div className="mt-1 flex justify-between text-xs text-zinc-500">
                        <span>{new Date(t.started_at).toLocaleString()}</span>
                        <span>{loadingId === t.trace_id ? "loading…" : ms(t.duration_ms)}</span>
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card
            title={selected ? `Steps · ${selected.workflow}` : "Steps"}
            right={selected ? <StatusPill status={selected.status} /> : undefined}
          >
            {!selected ? (
              <div className="text-sm text-zinc-500">Select a run to see its steps.</div>
            ) : selected.steps.length === 0 ? (
              <div className="text-sm text-zinc-500">This run recorded no steps.</div>
            ) : (
              <ol className="space-y-3">
                {selected.steps.map((s) => (
                  <li key={s.seq} className="rounded-2xl border border-zinc-900 bg-zinc-950 px-4 py-3">
                    <div className="flex items-center justify-between gap-3">
                      <span className="text-sm font-semibold">
                        {s.seq}. {s.step}
                      </span>
                      <span className="text-xs text-zinc-500">{ms(s.duration_ms)}</span>
                    </div>
                    {s.decision && (
                      <div className="mt-1 text-sm text-zinc-300">
                        Decision: <span className="font-mono">{s.decision}</span>
                      </div>
                    )}
                    {s.data && Object.keys(s.data).length > 0 && (
                      <pre className="mt-2 overflow-x-auto rounded-xl bg-zinc-900/60 p-3 text-xs text-zinc-400">
                        {JSON.stringify(s.data, null, 2)}
                      </pre>
                    )}
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>
      </div>
    </Shell>
  );
}
