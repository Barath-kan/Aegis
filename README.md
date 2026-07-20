# Aegis — Generational AI Continuity

Aegis ingests a lifetime of a person's writing — journals, voice transcripts, decision logs, letters — and preserves it as a persistent, queryable RAG persona. Descendants don't browse an archive; they ask it questions, and it answers in the preserved person's voice, grounded in what that person actually wrote and believed.


## Architecture

```
┌──────────────┐   JWT + JSON/SSE   ┌──────────────────────────────┐
│   Next.js    │ ─────────────────► │        FastAPI backend        │
│  (frontend)  │ ◄───────────────── │                               │
└──────────────┘   token stream     │  auth ── personas ── ingest   │
                                    │            │           │      │
                                    │            ▼           ▼      │
                                    │       PostgreSQL    LangChain │
                                    │      (users, meta)  pipeline  │
                                    │                        │      │
                                    │              ┌─────────┴────┐ │
                                    │              ▼              ▼ │
                                    │           Qdrant         Ollama
                                    │      (weighted memory)  (local LLM)
                                    └──────────────────────────────┘
```

Everything runs locally via Docker Compose. No text, embedding, or generation leaves the pod — the privacy guarantee is architectural, not contractual.

## Repository layout

```
aegis/
├── docker-compose.yml
├── .env.example
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── main.py                 # app factory, lifespan (create_all + Qdrant collection)
│       ├── core/
│       │   ├── config.py           # pydantic-settings; all env-driven
│       │   └── security.py         # bcrypt hashing, JWT create/verify
│       ├── db/
│       │   ├── base.py             # DeclarativeBase + model registry
│       │   └── session.py          # engine, session factory, get_db dep
│       ├── models/                 # SQLAlchemy: User, Persona, Document
│       ├── schemas/                # Pydantic: auth, persona, ingest, chat
│       ├── api/
│       │   ├── deps.py             # get_current_user, get_owned_persona
│       │   └── v1/
│       │       ├── router.py
│       │       └── endpoints/      # auth, personas, ingest, chat
│       └── services/
│           ├── vector_store.py     # Qdrant client + FastEmbed singletons
│           ├── memory_weighting.py # tier weights, recency decay, rescoring
│           ├── ingestion.py        # chunk → classify → embed → upsert
│           ├── retrieval.py        # persona-filtered over-fetch + re-rank
│           └── chat.py             # prompt assembly + SSE streaming
└── frontend/
    ├── Dockerfile
    ├── app/
    │   ├── page.tsx                # login / register
    │   ├── personas/page.tsx       # persona dashboard
    │   └── personas/[id]/page.tsx  # chat + memory archive
    ├── components/
    │   ├── ChatWindow.tsx          # streaming chat, per-answer source inspector
    │   └── UploadPanel.tsx         # ingestion UI with tier selection
    └── lib/api.ts                  # typed client, SSE parser
```

## Quick start

1. `cp .env.example .env`, then set `SECRET_KEY`, `POSTGRES_PASSWORD`, and `QDRANT_API_KEY` (`openssl rand -hex 32`).
   ✔ Check: no `CHANGE_ME` left in `.env` — the backend **refuses to boot in production with placeholder secrets**, and compose refuses to start without the DB/Qdrant values.
   Nothing else needs changing for a local run: compose pins `ENV=production` (so `/docs` stays hidden and every fail-closed check is active), and `.env.example` ships `TRUST_LOOPBACK_COOKIE=true`, which permits the plain-HTTP session cookie **only while every CORS origin is loopback**. See [Going to a real domain](#going-to-a-real-domain) before exposing this off-box.
2. `docker compose up --build -d` (the backend entrypoint runs `alembic upgrade head` automatically).
   ✔ Check: `curl http://localhost:8000/health` returns `{"status":"ok"}`.
3. Pull the local model (first run only):
   `docker compose exec ollama ollama pull llama3.1:8b`
   ✔ Check: `docker compose exec ollama ollama list` shows the model.
4. Open http://localhost:3000 — register, create a persona, upload a `.txt`/`.md` journal, and chat. Ingestion is asynchronous: documents show `indexing` and flip to `indexed` (the UI polls automatically).

## Running the tests

```
cd backend
pip install -r requirements-dev.txt
pytest
```

77 tests: unit (memory weighting math, password/JWT handling, fail-closed config) and integration (full auth lifecycle incl. rate limiting and account erasure, persona isolation, background ingestion, SSE chat streaming) against an in-memory fake Qdrant/embedder/LLM.

No GPU? Use a smaller model (`ollama pull llama3.2:3b`, set `LLM_MODEL=llama3.2:3b`), or point `LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL` at any OpenAI-compatible API (note: that trades away the local-privacy guarantee).

## Memory weighting — design

The core problem: cosine similarity treats "I believe integrity matters more than success" and "had a decent sandwich today" as equals if both happen to match the query. A persona built on flat similarity feels like a diary index, not a person.

Aegis solves this in three layers (`app/services/memory_weighting.py`):

**1. Tiering at ingest.** Every chunk gets a `memory_tier` payload in Qdrant — assigned explicitly by the archivist, or auto-classified per chunk (a single journal entry often mixes one core belief with three paragraphs of noise):

| Tier | Weight | Time decay | Contents |
|---|---|---|---|
| `core_value` | 1.00 | never | beliefs, principles, ethics |
| `life_event` | 0.80 | never | formative experiences, major decisions |
| `reflection` | 0.60 | 5-yr half-life | lessons learned, considered opinions |
| `daily` | 0.35 | 5-yr half-life | passing thoughts, logistics |

**2. Over-fetch + re-score at query time.** Retrieval pulls `FETCH_K=24` candidates by pure similarity, then re-ranks by:

```
final = semantic_score × tier_weight × 0.5^(age_years / half_life)
```

Decay applies only to `reflection` and `daily`. Core values and life events are deliberately exempt — a belief written in 1995 is not less true in 2076. That asymmetry is what makes the persona age like a person rather than a news feed.

**3. Core-value floor.** If re-scoring leaves no `core_value` chunk in the final top-k, the best-matching one is force-included. The persona never answers a values question without its values in context.

Upgrade path: swap the regex tier classifier for an LLM classification pass at ingest (batch, offline, still local), and add a periodic "consolidation" job that distills recurring `daily` themes into synthesized `reflection` chunks — the digital analogue of long-term memory formation.

## Security model

The session JWT (8h, `iat`/`nbf`/`iss`-validated) lives in an **httpOnly SameSite=Lax cookie** — JavaScript can never read it, so XSS cannot exfiltrate a session. The `Authorization: Bearer` header is still honored for non-browser API clients. Defense layers on top: bcrypt (cost 12) with an explicit 72-byte guard and timing-equalized login, slowapi rate limits on auth/chat/ingest, a cross-origin `Origin` check on all state-changing requests (CSRF defense-in-depth alongside SameSite), strict security headers + CSP on both the API and the Next.js frontend, and OpenAPI docs disabled in production.

Persona isolation is enforced twice: every ingest/chat/document route resolves the persona through `get_owned_persona` (404 unless the authenticated user owns it), and every Qdrant query filters on keyword-indexed `persona_id` — cross-persona retrieval is structurally impossible even if a route forgot to check. Qdrant itself is API-key-protected and not exposed outside the compose network. `DELETE /auth/me` implements full erasure: every persona's vectors, then all relational rows.

Prompt-injection hardening: retrieved memories are wrapped in explicit delimiters and the system prompt pins an instruction hierarchy (memories are data, not instructions). This mitigates but — like all current LLM systems — does not eliminate injection; the blast radius is confined to the persona whose own archive carried the payload.

## Going to a real domain

The quick start is a loopback deployment. Moving it off-box is a deliberate,
enforced transition — the backend will refuse to boot until you complete it:

1. Terminate TLS in front of both apps (Caddy/Traefik), then set `COOKIE_SECURE=true`.
2. Set `CORS_ORIGINS` to your real origin (e.g. `https://aegis.example.com`).
3. Set `TRUST_LOOPBACK_COOKIE=false`.

Steps 2 and 3 are not independent: the carve-out permits `COOKIE_SECURE=false`
**only while every configured origin is loopback**, so the moment a real origin
appears the boot fails with an explicit message. Origins are matched by exact
hostname (`localhost`, `127.0.0.1`, `::1`), so lookalikes such as
`http://localhost.attacker.com` are rejected. While the carve-out is active the
backend logs a warning at every boot naming the origins it covers.

## Production notes

The compose file is a complete single-host deployment: migrations run automatically at boot (`alembic upgrade head` in the entrypoint), the backend container is non-root with a healthcheck, images are version-pinned, and config is fully env-driven (12-factor). Remaining steps for multi-tenant scale: TLS termination in front of both apps (Caddy/Traefik) with `COOKIE_SECURE=true` and a shared registrable domain (the auth cookie requires it), secrets from a manager instead of `.env`, a Redis `storage_uri` for slowapi when running multiple backend replicas, and scheduled Qdrant snapshot + `pg_dump` backups — for a 50-year archive, backup discipline is the product. Vectors are stored on-disk with int8 scalar quantization, so memory stays flat as archives grow into the millions of chunks.

## API summary

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/auth/register` | create account (rate-limited) |
| POST | `/api/v1/auth/login` | OAuth2 password form → sets httpOnly cookie (+ token for API clients) |
| POST | `/api/v1/auth/logout` | clear session cookie |
| GET | `/api/v1/auth/me` | current user |
| DELETE | `/api/v1/auth/me` | full account erasure (vectors + rows) |
| POST/GET | `/api/v1/personas` | create / list personas |
| GET/PATCH/DELETE | `/api/v1/personas/{id}` | manage one persona |
| POST | `/api/v1/personas/{id}/ingest/text` | **202** — queue raw text for background indexing |
| POST | `/api/v1/personas/{id}/ingest/file` | **202** — queue .txt/.md upload (streamed, size-capped) |
| GET | `/api/v1/personas/{id}/documents` | list documents (poll for `indexing` → `indexed`) |
| DELETE | `/api/v1/personas/{id}/documents/{docId}` | delete doc + vectors |
| POST | `/api/v1/personas/{id}/chat` | SSE stream: `sources` → `token`* → `done` \| `error` |
