"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { login, register } from "@/lib/api";

export default function AuthPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (mode === "register") await register(email, password, fullName);
      await login(email, password);
      router.push("/personas");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-md rounded-2xl border border-aegis-border bg-aegis-panel p-8 shadow-2xl">
        <h1 className="text-3xl font-semibold tracking-tight text-aegis-gold">
          Aegis
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          A voice that outlasts a lifetime.
        </p>

        <form onSubmit={onSubmit} className="mt-8 space-y-4">
          {mode === "register" && (
            <input
              className="w-full rounded-lg border border-aegis-border bg-aegis-bg px-4 py-2.5 text-sm outline-none focus:border-aegis-accent"
              placeholder="Full name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
          )}
          <input
            className="w-full rounded-lg border border-aegis-border bg-aegis-bg px-4 py-2.5 text-sm outline-none focus:border-aegis-accent"
            type="email"
            required
            placeholder="Email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <input
            className="w-full rounded-lg border border-aegis-border bg-aegis-bg px-4 py-2.5 text-sm outline-none focus:border-aegis-accent"
            type="password"
            required
            minLength={8}
            placeholder="Password (8+ characters)"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />

          {error && <p className="text-sm text-red-400">{error}</p>}

          <button
            disabled={busy}
            className="w-full rounded-lg bg-aegis-accent px-4 py-2.5 text-sm font-medium text-aegis-bg transition hover:opacity-90 disabled:opacity-50"
          >
            {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
          </button>
        </form>

        <button
          onClick={() => setMode(mode === "login" ? "register" : "login")}
          className="mt-6 text-sm text-slate-400 hover:text-slate-200"
        >
          {mode === "login"
            ? "New here? Create an account"
            : "Already have an account? Sign in"}
        </button>
      </div>
    </main>
  );
}
