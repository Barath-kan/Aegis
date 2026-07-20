"use client";

import { FormEvent, useEffect, useState } from "react";
import { DocumentOut, listDocuments, uploadFile } from "@/lib/api";

export default function UploadPanel({ personaId }: { personaId: string }) {
  const [docs, setDocs] = useState<DocumentOut[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [sourceType, setSourceType] = useState("journal");
  const [tier, setTier] = useState("auto");
  const [authoredOn, setAuthoredOn] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const refresh = () =>
    listDocuments(personaId).then(setDocs).catch((e) => setError(e.message));

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [personaId]);

  // Indexing is asynchronous (202 Accepted): poll while any document is
  // still `indexing`, then stop.
  const anyIndexing = docs.some((d) => d.status === "indexing");
  useEffect(() => {
    if (!anyIndexing) return;
    const t = setInterval(refresh, 1500);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anyIndexing, personaId]);

  async function onUpload(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      await uploadFile(personaId, file, sourceType, tier, authoredOn || null);
      setFile(null);
      await refresh(); // shows the new doc as `indexing`; polling takes over
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <aside className="flex h-full flex-col rounded-2xl border border-aegis-border bg-aegis-panel p-5">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-aegis-gold">
        Memory archive
      </h2>

      <form onSubmit={onUpload} className="mt-4 space-y-3">
        <input
          type="file"
          accept=".txt,.md"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          className="w-full text-xs text-slate-400 file:mr-3 file:rounded-lg file:border-0 file:bg-aegis-accent file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-aegis-bg"
        />
        <div className="grid grid-cols-2 gap-2">
          <select
            value={sourceType}
            onChange={(e) => setSourceType(e.target.value)}
            className="rounded-lg border border-aegis-border bg-aegis-bg px-2 py-1.5 text-xs"
          >
            <option value="journal">Journal</option>
            <option value="voice_transcript">Voice transcript</option>
            <option value="decision_log">Decision log</option>
            <option value="letter">Letter</option>
            <option value="other">Other</option>
          </select>
          <select
            value={tier}
            onChange={(e) => setTier(e.target.value)}
            className="rounded-lg border border-aegis-border bg-aegis-bg px-2 py-1.5 text-xs"
          >
            <option value="auto">Auto-classify tier</option>
            <option value="core_value">Core value</option>
            <option value="life_event">Life event</option>
            <option value="reflection">Reflection</option>
            <option value="daily">Daily</option>
          </select>
        </div>
        <input
          type="date"
          value={authoredOn}
          onChange={(e) => setAuthoredOn(e.target.value)}
          className="w-full rounded-lg border border-aegis-border bg-aegis-bg px-2 py-1.5 text-xs text-slate-400"
        />
        <button
          disabled={!file || busy}
          className="w-full rounded-lg bg-aegis-gold px-3 py-2 text-xs font-medium text-aegis-bg hover:opacity-90 disabled:opacity-40"
        >
          {busy ? "Uploading…" : "Ingest memory"}
        </button>
        {error && <p className="text-xs text-red-400">{error}</p>}
      </form>

      <ul className="mt-5 flex-1 space-y-2 overflow-y-auto">
        {docs.map((d) => (
          <li
            key={d.id}
            className="rounded-lg border border-aegis-border bg-aegis-bg px-3 py-2"
          >
            <p className="truncate text-xs font-medium text-slate-200">
              {d.filename}
            </p>
            <p className="mt-0.5 text-[11px] text-slate-500">
              {d.source_type} · {d.memory_tier} · {d.chunk_count} chunks ·{" "}
              {d.status}
            </p>
          </li>
        ))}
        {docs.length === 0 && (
          <li className="text-xs text-slate-500">
            Nothing ingested yet. Upload journals, transcripts, or letters.
          </li>
        )}
      </ul>
    </aside>
  );
}
