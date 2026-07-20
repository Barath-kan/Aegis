"use client";

import { useEffect, useRef, useState } from "react";
import { ChatTurn, RetrievedMemory, streamChat } from "@/lib/api";

interface Message extends ChatTurn {
  sources?: RetrievedMemory[];
}

const TIER_COLORS: Record<string, string> = {
  core_value: "text-aegis-gold border-aegis-gold/40",
  life_event: "text-aegis-accent border-aegis-accent/40",
  reflection: "text-emerald-300 border-emerald-300/30",
  daily: "text-slate-400 border-slate-500/30",
};

export default function ChatWindow({
  personaId,
  personaName,
}: {
  personaId: string;
  personaName: string;
}) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function send() {
    const text = input.trim();
    if (!text || streaming) return;
    setInput("");
    setStreaming(true);

    const history: ChatTurn[] = messages.map(({ role, content }) => ({
      role,
      content,
    }));

    setMessages((m) => [
      ...m,
      { role: "user", content: text },
      { role: "assistant", content: "" },
    ]);

    const patchLast = (fn: (msg: Message) => Message) =>
      setMessages((m) => [...m.slice(0, -1), fn(m[m.length - 1])]);

    try {
      await streamChat(personaId, text, history, {
        onSources: (sources) => patchLast((msg) => ({ ...msg, sources })),
        onToken: (t) => patchLast((msg) => ({ ...msg, content: msg.content + t })),
        onError: (detail) =>
          patchLast((msg) => ({
            ...msg,
            content: msg.content || `⚠ ${detail}`,
          })),
        onDone: () => setStreaming(false),
      });
    } finally {
      setStreaming(false);
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 space-y-6 overflow-y-auto pr-2">
        {messages.length === 0 && (
          <div className="mt-16 text-center text-sm text-slate-500">
            Ask {personaName} anything — about their life, their values,
            <br />
            or what they would think of a decision you&apos;re facing.
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={m.role === "user" ? "flex justify-end" : ""}>
            <div
              className={
                m.role === "user"
                  ? "max-w-[80%] rounded-2xl rounded-br-sm bg-aegis-accent/15 px-4 py-3 text-sm"
                  : "max-w-[85%] rounded-2xl rounded-bl-sm border border-aegis-border bg-aegis-panel px-4 py-3 text-sm leading-relaxed"
              }
            >
              {m.content || (streaming && i === messages.length - 1 ? "…" : "")}
              {m.sources && m.sources.length > 0 && (
                <details className="mt-3 border-t border-aegis-border pt-2">
                  <summary className="cursor-pointer text-xs text-slate-500">
                    {m.sources.length} memories consulted
                  </summary>
                  <ul className="mt-2 space-y-2">
                    {m.sources.map((s, j) => (
                      <li
                        key={j}
                        className={`rounded-lg border px-3 py-2 text-xs ${
                          TIER_COLORS[s.memory_tier] ?? TIER_COLORS.daily
                        }`}
                      >
                        <span className="font-medium uppercase tracking-wide">
                          {s.memory_tier.replace("_", " ")}
                        </span>
                        {s.authored_on && (
                          <span className="ml-2 opacity-70">{s.authored_on}</span>
                        )}
                        <span className="ml-2 opacity-70">
                          score {s.final_score.toFixed(3)}
                        </span>
                        <p className="mt-1 text-slate-300">{s.text}</p>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      <div className="mt-4 flex gap-3">
        <textarea
          rows={1}
          className="flex-1 resize-none rounded-xl border border-aegis-border bg-aegis-panel px-4 py-3 text-sm outline-none focus:border-aegis-accent"
          placeholder={`Ask ${personaName}…`}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send();
            }
          }}
        />
        <button
          onClick={send}
          disabled={streaming || !input.trim()}
          className="rounded-xl bg-aegis-accent px-5 text-sm font-medium text-aegis-bg hover:opacity-90 disabled:opacity-40"
        >
          {streaming ? "…" : "Send"}
        </button>
      </div>
    </div>
  );
}
