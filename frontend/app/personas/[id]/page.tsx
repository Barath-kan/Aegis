"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import ChatWindow from "@/components/ChatWindow";
import UploadPanel from "@/components/UploadPanel";
import { getPersona, Persona } from "@/lib/api";

export default function PersonaDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [persona, setPersona] = useState<Persona | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    // Session lives in an httpOnly cookie; a 401 redirects to "/" via apiFetch.
    getPersona(id).then(setPersona).catch((e) => setError(e.message));
  }, [id, router]);

  if (error)
    return (
      <main className="mx-auto max-w-3xl px-6 py-16 text-sm text-red-400">
        {error} — <Link href="/personas" className="underline">back to personas</Link>
      </main>
    );
  if (!persona)
    return (
      <main className="mx-auto max-w-3xl px-6 py-16 text-sm text-slate-500">
        Loading…
      </main>
    );

  return (
    <main className="mx-auto flex h-screen max-w-6xl flex-col px-6 py-6">
      <header className="mb-4 flex items-center justify-between">
        <div>
          <Link href="/personas" className="text-xs text-slate-500 hover:text-slate-300">
            ← All personas
          </Link>
          <h1 className="text-xl font-semibold text-aegis-gold">{persona.name}</h1>
          <p className="text-xs text-slate-400">
            {persona.relationship_to_owner}
            {persona.birth_year ? ` · b. ${persona.birth_year}` : ""}
          </p>
        </div>
      </header>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-6 lg:grid-cols-[1fr_320px]">
        <section className="min-h-0">
          <ChatWindow personaId={persona.id} personaName={persona.name} />
        </section>
        <UploadPanel personaId={persona.id} />
      </div>
    </main>
  );
}
