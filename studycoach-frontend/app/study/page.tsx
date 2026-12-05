// Owner: B (B-031: concept browser; grounded Q&A goes through A's /learn UI, A-021/A-031)
"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Shell } from "@/components/Shell";
import { Card, Pill } from "@/components/UI";
import { api, COURSE_ID, errorText, type ConceptDetail, type ConceptOut } from "@/components/knowledge/client";

export default function StudyPage() {
  const [concepts, setConcepts] = useState<ConceptOut[] | null>(null);
  const [detail, setDetail] = useState<ConceptDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<ConceptOut[]>(`/api/v1/courses/${COURSE_ID}/concepts`).then(setConcepts).catch((e) => setError(errorText(e)));
  }, []);

  async function open(id: string) {
    try {
      setDetail(await api<ConceptDetail>(`/api/v1/concepts/${encodeURIComponent(id)}`));
    } catch (e) {
      setError(errorText(e));
    }
  }

  const names = new Map((concepts ?? []).map((c) => [c.concept_id, c.name]));

  return (
    <Shell>
      <div className="grid gap-6 md:grid-cols-[1fr_1.3fr]">
        <Card title="Concepts" subtitle="Prerequisites first">
          {error && <p className="text-sm text-rose-300" role="alert">{error}</p>}
          {concepts === null && !error && <p className="text-sm text-zinc-400">Loading…</p>}
          <ol className="space-y-1">
            {concepts?.map((c, i) => (
              <li key={c.concept_id}>
                <button onClick={() => open(c.concept_id)}
                        className={`w-full rounded-xl px-3 py-2 text-left text-sm hover:bg-zinc-900/60 ${detail?.concept_id === c.concept_id ? "bg-zinc-900/80" : ""}`}>
                  <span className="mr-2 text-xs text-zinc-500">{i + 1}.</span>{c.name}
                </button>
              </li>
            ))}
          </ol>
        </Card>

        <Card title={detail?.name ?? "Select a concept"} subtitle={detail?.concept_id}>
          {!detail && <p className="text-sm text-zinc-400">Pick a concept to see what it builds on and what it unlocks.</p>}
          {detail && (
            <div className="space-y-4 text-sm">
              {detail.description && <p className="text-zinc-300">{detail.description}</p>}
              <Section title="Builds on" items={detail.prerequisites ?? []} names={names} onOpen={open} />
              <Section title="Unlocks" items={detail.successors ?? []} names={names} onOpen={open} />
              <div>
                <div className="text-xs uppercase tracking-wide text-zinc-500">Common misconceptions</div>
                {(detail.misconceptions ?? []).length === 0 ? (
                  <p className="text-zinc-500">None listed.</p>
                ) : (
                  <ul className="mt-1 list-disc pl-5 text-zinc-300">
                    {detail.misconceptions?.map((m) => <li key={m.misconception_id}>{m.name}</li>)}
                  </ul>
                )}
              </div>
              <div className="flex gap-3 pt-2">
                <Link href="/diagnose" className="text-zinc-200 underline underline-offset-4">Ask a question</Link>
                <Link href="/practice" className="text-zinc-200 underline underline-offset-4">Practice</Link>
              </div>
            </div>
          )}
        </Card>
      </div>
    </Shell>
  );
}

function Section({ title, items, names, onOpen }: {
  title: string;
  items: { [key: string]: unknown }[];
  names: Map<string, string>;
  onOpen: (id: string) => void;
}) {
  return (
    <div>
      <div className="text-xs uppercase tracking-wide text-zinc-500">{title}</div>
      {items.length === 0 ? (
        <p className="text-zinc-500">Nothing.</p>
      ) : (
        <div className="mt-1 flex flex-wrap gap-2">
          {items.map((it) => {
            const id = String(it.concept_id);
            return (
              <button key={id} onClick={() => onOpen(id)}><Pill>{String(it.name ?? names.get(id) ?? id)}</Pill></button>
            );
          })}
        </div>
      )}
    </div>
  );
}
