"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { createPersona, listPersonas, logout, Persona } from "@/lib/api";

export default function PersonasPage() {
  const router = useRouter();
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [relation, setRelation] = useState("self");
  const [birthYear, setBirthYear] = useState("");
  const [biography, setBiography] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    // Session lives in an httpOnly cookie; a 401 redirects to "/" via apiFetch.
    listPersonas().then(setPersonas).catch((e) => setError(e.message));
  }, [router]);

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const p = await createPersona({
        name,
        relationship_to_owner: relation,
        birth_year: birthYear ? Number(birthYear) : null,
        biography,
      });
      setPersonas((prev) => [...prev, p]);
      setShowForm(false);
      setName("");
      setBiography("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create persona");
    }
  }

  return (
    <main className="mx-auto max-w-4xl px-6 py-12">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-aegis-gold">Your personas</h1>
          <p className="mt-1 text-sm text-slate-400">
            Each persona is a preserved voice — yours, or someone you steward.
          </p>
        </div>
        <div className="flex gap-3">
          <button
            onClick={() => setShowForm((s) => !s)}
            className="rounded-lg bg-aegis-accent px-4 py-2 text-sm font-medium text-aegis-bg hover:opacity-90"
          >
            {showForm ? "Cancel" : "New persona"}
          </button>
          <button
            onClick={async () => {
              await logout();
              router.replace("/");
            }}
            className="rounded-lg border border-aegis-border px-4 py-2 text-sm text-slate-300 hover:bg-aegis-panel"
          >
            Sign out
          </button>
        </div>
      </header>

      {error && <p className="mt-4 text-sm text-red-400">{error}</p>}

      {showForm && (
        <form
          onSubmit={onCreate}
          className="mt-8 space-y-4 rounded-2xl border border-aegis-border bg-aegis-panel p-6"
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <input
              required
              className="rounded-lg border border-aegis-border bg-aegis-bg px-4 py-2.5 text-sm outline-none focus:border-aegis-accent"
              placeholder="Name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <input
              className="rounded-lg border border-aegis-border bg-aegis-bg px-4 py-2.5 text-sm outline-none focus:border-aegis-accent"
              placeholder="Relationship (self, grandfather…)"
              value={relation}
              onChange={(e) => setRelation(e.target.value)}
            />
            <input
              className="rounded-lg border border-aegis-border bg-aegis-bg px-4 py-2.5 text-sm outline-none focus:border-aegis-accent"
              placeholder="Birth year"
              inputMode="numeric"
              value={birthYear}
              onChange={(e) => setBirthYear(e.target.value.replace(/\D/g, ""))}
            />
          </div>
          <textarea
            className="h-24 w-full rounded-lg border border-aegis-border bg-aegis-bg px-4 py-2.5 text-sm outline-none focus:border-aegis-accent"
            placeholder="Short biography — who is this person?"
            value={biography}
            onChange={(e) => setBiography(e.target.value)}
          />
          <button className="rounded-lg bg-aegis-gold px-4 py-2 text-sm font-medium text-aegis-bg hover:opacity-90">
            Create persona
          </button>
        </form>
      )}

      <ul className="mt-8 grid grid-cols-1 gap-4 sm:grid-cols-2">
        {personas.map((p) => (
          <li key={p.id}>
            <Link
              href={`/personas/${p.id}`}
              className="block rounded-2xl border border-aegis-border bg-aegis-panel p-6 transition hover:border-aegis-accent"
            >
              <h2 className="text-lg font-medium text-slate-100">{p.name}</h2>
              <p className="mt-0.5 text-xs uppercase tracking-wide text-aegis-gold">
                {p.relationship_to_owner}
                {p.birth_year ? ` · b. ${p.birth_year}` : ""}
              </p>
              <p className="mt-3 line-clamp-3 text-sm text-slate-400">
                {p.biography || "No biography yet."}
              </p>
            </Link>
          </li>
        ))}
        {personas.length === 0 && !showForm && (
          <li className="col-span-full rounded-2xl border border-dashed border-aegis-border p-10 text-center text-sm text-slate-500">
            No personas yet. Create one to begin preserving a voice.
          </li>
        )}
      </ul>
    </main>
  );
}
