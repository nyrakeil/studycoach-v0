// Owner: B
import type { SubmissionResult } from "@/components/knowledge/client";

const STATE: Record<string, string> = {
  insufficient_evidence: "An estimate is shown from 3 graded answers on this concept.",
  learning: "Learning: keep practising.",
  mastered: "Mastered (estimate).",
};

export function MasteryChange({ m }: { m: SubmissionResult["mastery"] }) {
  const pct = (p: number) => `${Math.round(p * 100)}%`;
  return (
    <div className="rounded-2xl border border-zinc-800/80 p-4">
      <div className="text-xs uppercase tracking-wide text-zinc-500">Mastery estimate · {m.concept_id}</div>
      {m.state === "insufficient_evidence" ? (
        // No percentage below the minimum evidence: the stored BKT value is not an estimate yet.
        <div className="mt-1 text-lg font-semibold">
          Not enough evidence yet · {m.n_observations} of 3 graded answers
        </div>
      ) : (
        <>
          <div className="mt-1 text-lg font-semibold">
            {pct(m.p_before)} → {pct(m.p_after)}
          </div>
          <div className="mt-2 h-2 w-full rounded-full bg-zinc-900">
            <div className="h-2 rounded-full bg-zinc-300" style={{ width: pct(m.p_after) }} />
          </div>
        </>
      )}
      <div className="mt-2 text-sm text-zinc-300">{STATE[m.state] ?? m.state}</div>
      <div className="text-xs text-zinc-500">{m.n_observations} graded answer(s). BKT with uncalibrated parameters.</div>
    </div>
  );
}
