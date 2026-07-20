const API =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const V1 = `${API}/api/v1`;

// Auth model: the API sets an httpOnly cookie on login. JavaScript never
// sees or stores the token (XSS cannot exfiltrate it) — every request just
// rides with credentials: "include".

// ---------- types ----------
export interface Persona {
  id: string;
  name: string;
  relationship_to_owner: string;
  birth_year: number | null;
  biography: string;
  voice_profile: string;
  created_at: string;
}

export interface DocumentOut {
  id: string;
  filename: string;
  source_type: string;
  memory_tier: string;
  authored_on: string | null;
  chunk_count: number;
  status: string; // indexing | indexed | failed
  created_at: string;
}

export interface IngestAccepted {
  document: DocumentOut;
}

export interface RetrievedMemory {
  text: string;
  memory_tier: string;
  source_type: string;
  authored_on: string | null;
  semantic_score: number;
  final_score: number;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

// ---------- core fetch ----------
async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${V1}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      ...(init.body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...init.headers,
    },
  });
  if (res.status === 401 && typeof window !== "undefined") {
    window.location.href = "/";
    throw new Error("Session expired");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Request failed (${res.status})`);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// ---------- auth ----------
export async function register(email: string, password: string, fullName: string) {
  return apiFetch("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password, full_name: fullName }),
  });
}

export async function login(email: string, password: string): Promise<void> {
  const form = new URLSearchParams({ username: email, password });
  const res = await fetch(`${V1}/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? "Login failed");
  }
  // Cookie is set by the server; nothing to store client-side.
}

export async function logout(): Promise<void> {
  await fetch(`${V1}/auth/logout`, { method: "POST", credentials: "include" });
}

// ---------- personas ----------
export const listPersonas = () => apiFetch<Persona[]>("/personas");
export const getPersona = (id: string) => apiFetch<Persona>(`/personas/${id}`);
export const createPersona = (payload: {
  name: string;
  relationship_to_owner: string;
  birth_year: number | null;
  biography: string;
}) => apiFetch<Persona>("/personas", { method: "POST", body: JSON.stringify(payload) });

// ---------- ingestion ----------
export const listDocuments = (personaId: string) =>
  apiFetch<DocumentOut[]>(`/personas/${personaId}/documents`);

export function uploadFile(
  personaId: string,
  file: File,
  sourceType: string,
  memoryTier: string,
  authoredOn: string | null
): Promise<IngestAccepted> {
  const form = new FormData();
  form.append("file", file);
  form.append("source_type", sourceType);
  form.append("memory_tier", memoryTier);
  if (authoredOn) form.append("authored_on", authoredOn);
  return apiFetch<IngestAccepted>(`/personas/${personaId}/ingest/file`, {
    method: "POST",
    body: form,
  });
}

// ---------- streaming chat (SSE over fetch) ----------
export async function streamChat(
  personaId: string,
  message: string,
  history: ChatTurn[],
  handlers: {
    onSources: (s: RetrievedMemory[]) => void;
    onToken: (t: string) => void;
    onError: (msg: string) => void;
    onDone: () => void;
  }
): Promise<void> {
  const res = await fetch(`${V1}/personas/${personaId}/chat`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, history }),
  });
  if (res.status === 401 && typeof window !== "undefined") {
    window.location.href = "/";
    return;
  }
  if (!res.ok || !res.body) {
    handlers.onError(`Chat request failed (${res.status})`);
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    // SSE frames are separated by a blank line.
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";

    for (const frame of frames) {
      let event = "message";
      let data = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7).trim();
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      if (!data) continue;
      try {
        if (event === "sources") handlers.onSources(JSON.parse(data));
        else if (event === "token") handlers.onToken(JSON.parse(data).t);
        else if (event === "error") handlers.onError(JSON.parse(data).detail);
        else if (event === "done") handlers.onDone();
      } catch {
        // skip malformed frame
      }
    }
  }
  handlers.onDone();
}
