"use client";

import { useEffect, useState } from "react";
import { Shell } from "@/components/Shell";
import { Card, Pill } from "@/components/UI";
import { supabase } from "@/lib/supabaseClient";
import { fetchJson } from "@/lib/api";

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

export default function PatternsPage() {
  const [userId, setUserId] = useState<string | null>(null);
  const [rows, setRows] = useState<PatternRow[]>([]);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      // 1) Real session (Supabase)
      if (supabase) {
        const { data } = await supabase.auth.getSession();
        if (data.session) {
          setUserId(data.session.user.id);
          return;
        }
      }

      // 2) Demo session fallback (must be UUID)
      const demo = getDemoUserId();
      if (demo) {
        setUserId(demo);
        return;
      }

      // 3) Otherwise -> login
      window.location.href = "/login";
    })();
  }, []);

  useEffect(() => {
    (async () => {
      if (!userId) return;
      setErr(null);

      try {
        const out = await fetchJson<PatternRow[]>(
          `/me/patterns?user_id=${encodeURIComponent(userId)}&limit=20`
        );
        setRows(out ?? []);
      } catch (e: any) {
        setErr(e?.message ?? "Failed to load patterns");
      }
    })();
  }, [userId]);

  return (
    <Shell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-2xl font-semibold">Patterns</div>
            <div className="text-sm text-zinc-400">
              Your recurring mistake fingerprints.
            </div>
          </div>
          <Pill>Frequency + last_seen</Pill>
        </div>

        {err && <div className="text-sm text-red-400">{err}</div>}

        <Card title="Top patterns">
          {rows.length === 0 ? (
            <div className="text-sm text-zinc-500">
              No patterns yet. Run Diagnose a few times, then come back to Drill.
            </div>
          ) : (
            <div className="space-y-3">
              {rows.map((r) => (
                <div
                  key={r.memory_unit_id}
                  className="rounded-3xl border border-zinc-900 bg-zinc-950 px-6 py-5"
                >
                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <div className="text-sm font-semibold">{r.pattern_key}</div>
                      <div className="mt-1 text-sm text-zinc-400">
                        {r.summary || "—"}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="text-sm font-semibold">{r.frequency}×</div>
                      <div className="text-xs text-zinc-500">
                        {r.last_seen ? new Date(r.last_seen).toLocaleString() : "—"}
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </Shell>
  );
}
