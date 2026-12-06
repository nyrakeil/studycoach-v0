// Owner: B (B-030)
"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Shell } from "@/components/Shell";
import { Button, Card, Pill } from "@/components/UI";
import { api, COURSE_ID, errorText, type DocumentOut } from "@/components/knowledge/client";

const ERRORS: Record<string, string> = {
  parse_failed: "The PDF could not be read.",
  no_text: "No extractable text (scanned PDF?).",
  embedding_failed: "Embedding failed. Delete and upload again.",
  storage_failed: "Saving failed. Delete and upload again.",
  ingestion_interrupted: "Processing was interrupted. Delete and upload again.",
};

function StatusPill({ d }: { d: DocumentOut }) {
  if (d.status === "ready") return <Pill tone="good">ready</Pill>;
  if (d.status === "failed") return <Pill tone="bad">failed</Pill>;
  return <Pill>processing…</Pill>;
}

export default function KnowledgePage() {
  const [docs, setDocs] = useState<DocumentOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      setDocs(await api<DocumentOut[]>(`/api/v1/documents?course_id=${COURSE_ID}`));
      setError(null);
    } catch (e) {
      setError(errorText(e));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // Poll while something is processing (ingestion runs in the background).
  useEffect(() => {
    if (!docs?.some((d) => d.status === "processing")) return;
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, [docs, load]);

  async function upload() {
    const file = fileRef.current?.files?.[0];
    if (!file) return;
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("course_id", COURSE_ID);
      const d = await api<DocumentOut>("/api/v1/documents", { method: "POST", form });
      setNotice(d.status === "processing" ? `Uploaded ${d.filename}. Processing can take a few minutes.` : `${d.filename} is already in your library.`);
      if (fileRef.current) fileRef.current.value = "";
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function remove(d: DocumentOut) {
    if (!confirm(`Delete ${d.filename}? Its chunks are removed; existing citations show "source deleted".`)) return;
    try {
      await api<void>(`/api/v1/documents/${d.document_id}`, { method: "DELETE" });
      await load();
    } catch (e) {
      setError(errorText(e));
    }
  }

  return (
    <Shell>
      <div className="space-y-6">
        <Card title="Knowledge base" subtitle="Upload course PDFs (max 20 MB, 100 pages). Answers and practice items are grounded only in your documents.">
          <div className="flex flex-col gap-3 md:flex-row md:items-center">
            <input ref={fileRef} type="file" accept="application/pdf,.pdf" className="text-sm text-zinc-300 file:mr-3 file:rounded-xl file:border-0 file:bg-zinc-800 file:px-3 file:py-2 file:text-zinc-100" />
            <Button onClick={upload} disabled={busy}>{busy ? "Uploading…" : "Upload PDF"}</Button>
          </div>
          {notice && <p className="mt-3 text-sm text-emerald-300">{notice}</p>}
          {error && <p className="mt-3 text-sm text-rose-300" role="alert">{error}</p>}
        </Card>

        <Card title="Your documents" subtitle={`Course: ${COURSE_ID}`}>
          {docs === null && !error && <p className="text-sm text-zinc-400">Loading…</p>}
          {docs?.length === 0 && <p className="text-sm text-zinc-400">No documents yet.</p>}
          <ul className="divide-y divide-zinc-900">
            {docs?.map((d) => (
              <li key={d.document_id} className="flex flex-col gap-2 py-3 md:flex-row md:items-center md:justify-between">
                <div>
                  <div className="text-sm font-medium">{d.filename}</div>
                  <div className="text-xs text-zinc-400">
                    {d.page_count ?? "?"} pages · {d.chunk_count} chunks · {new Date(d.created_at).toLocaleString()}
                  </div>
                  {d.status === "failed" && <div className="text-xs text-rose-300">{ERRORS[d.error_code ?? ""] ?? d.error_code}</div>}
                  {d.flagged_chunk_count > 0 && (
                    <div className="text-xs text-amber-300">
                      {d.flagged_chunk_count} chunk(s) flagged as possible prompt injection and excluded from answers.
                    </div>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <StatusPill d={d} />
                  <Button variant="ghost" onClick={() => remove(d)}>Delete</Button>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </Shell>
  );
}
