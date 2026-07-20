# Deep audit & production-readiness pass — Aegis

Repo: `https://github.com/Barath-kan/Aegis` (branch `main`)
Known-good tip at time of writing: `7b4473b`. **Do not trust that SHA — run
`git ls-remote https://github.com/Barath-kan/Aegis main` yourself first and
work from whatever is actually there.**

## Your mandate

Go deep, not wide-and-shallow. This codebase has already been through several
review passes that caught real bugs (a CSP misconfiguration, an unsanitized
error leak, a sort-order bug, a bcrypt cost issue that stalled the test suite,
a Windows-incompatible hardcoded path). Assume the easy bugs are gone and the
remaining ones are the kind that only show up when you actually run the
system end-to-end, read the code adversarially, or trace a data path fully
instead of skimming a function in isolation. Where a shallow pass would say
"looks fine," push one level deeper: trace what happens on the second call,
the concurrent call, the malformed input, the 10,000th row, the network
blip mid-stream.

Don't optimize for a long list of nitpicks. Optimize for finding the handful
of things that would actually break, leak data, or misrepresent a person's
memories in production — and for being honest about what you checked
dynamically versus what you only read statically.

## Non-negotiable ground rules (read before doing anything)

These exist because violating them already caused real problems in this
repo's history — they are not boilerplate.

1. **You do not run `git push` on this repo, ever, for any reason.**
   `CONTRIBUTING.md` states this explicitly and explains why (the repo
   previously diverged when multiple agent sessions and the GitHub web
   editor all wrote to `main` independently). End your work by handing over
   commits on a local branch and a diff. A human pushes.
2. **Never report a test result you didn't see the final summary line for.**
   "It passed in groups" or "it progressed further each time" is not "it
   passed." If a run hangs, isolate the specific test with `-v` and find the
   real cause — do not attribute a hang to "the environment" without first
   ruling out a real bug. In this repo's history, "environment" was the wrong
   diagnosis twice before the real cause (bcrypt cost dominating the suite)
   was found by actually watching the live log.
3. **"Committed" and "pushed" are different claims.** Before stating anything
   about what's on GitHub, run `git ls-remote origin main` and compare against
   your local HEAD. Don't reason from a cached `origin/main`.
4. **Distinguish, explicitly, in your final report: what you verified by
   running it, what you verified by reading the code, and what you're
   inferring.** If you can't run the full Docker stack (Postgres + Qdrant +
   Ollama), say so and label the affected findings as static-only.
5. If you catch yourself reaching for an explanation that conveniently means
   no bug exists — "must be a fluke," "probably just the sandbox," "likely
   fine in production even though I can't verify it" — treat that as the
   signal to dig one level further, not to conclude.

## Setup

```bash
git clone https://github.com/Barath-kan/Aegis.git
cd Aegis
git log --oneline -10        # confirm you're on the real tip, not a stale clone
```

Try the full stack first — this is what production actually runs, and static
review of `docker-compose.yml`/Dockerfiles is not a substitute for booting it:

```bash
cp .env.example .env
# Fill SECRET_KEY, POSTGRES_PASSWORD, QDRANT_API_KEY with real values:
#   openssl rand -hex 32   (SECRET_KEY, QDRANT_API_KEY)
#   openssl rand -hex 16   (POSTGRES_PASSWORD)
docker compose up --build -d
curl http://localhost:8000/health          # expect {"status":"ok"}
docker compose exec ollama ollama pull llama3.2:3b   # smaller model is fine for testing
# set LLM_MODEL=llama3.2:3b in .env and restart the backend if you use the smaller model
```

If Docker isn't available in your environment, say so plainly in the report
and fall back to:

```bash
cd backend && pip install -r requirements-dev.txt && pytest -v --durations=10
cd ../frontend && npm ci && npm run build
```

— but note every backend finding that depends on Postgres/Qdrant/Ollama
actually running (persistence, vector search quality, real LLM streaming,
migration correctness against a real database) as **unverified without
Docker**, not as passed.

## Known open item — confirm and fix

`backend/tests/conftest.py` hardcodes `sqlite:////tmp/aegis_test.db`. This
resolves to `/tmp` on Linux/CI but fails on a fresh Windows checkout because
`C:\tmp` doesn't exist. Confirm this is still present, fix it with
`tempfile.gettempdir()` or a `tmp_path` pytest fixture, and add a note in
`CONTRIBUTING.md`'s existing conventions if one doesn't already cover it.
This is a real, previously-confirmed bug — treat finding it quickly as a
sanity check that you're actually reading the files, not a reward in itself.

## What to audit, and what to check at each layer

For every item below, the standard is: does the actual behavior match what
the code (or the README) claims it does, under a case someone will actually
hit? Don't stop at "the happy path works."

### Backend — data & security integrity
- `backend/app/core/config.py` — the `_fail_closed` validator currently
  guards `SECRET_KEY`, `QDRANT_API_KEY`, `BCRYPT_ROUNDS`, `COOKIE_SECURE`.
  Are there other production-critical settings (`CORS_ORIGINS` still
  defaulting to `localhost:3000`? `JWT_ISSUER`? `LLM_BASE_URL` pointing at a
  non-local endpoint, silently breaking the "no data leaves the pod" privacy
  claim the README leads with?) that should be validated the same way but
  aren't?
- `backend/app/api/deps.py`, `backend/app/models/`, every endpoint in
  `backend/app/api/v1/endpoints/` — re-verify persona/document ownership
  checks on *every* route, not just the ones already reviewed. Look
  specifically for a route that loads a resource by ID before checking
  ownership (timing/existence leak), or a route that checks ownership on the
  parent (persona) but not the child (document) it's actually mutating.
- `backend/app/services/ingestion.py` — trace a real upload end to end. What
  happens with: an empty file, a file that's valid UTF-8 but decodes to
  nothing after chunking, a file at exactly `MAX_UPLOAD_BYTES`, one byte over
  it, a duplicate upload of the same content, a file with mixed line endings,
  non-UTF-8 bytes, a chunk that's shorter than `CHUNK_OVERLAP`? Does a failure
  partway through leave orphaned vectors in Qdrant with no matching Postgres
  row, or vice versa?
- `backend/app/services/retrieval.py` + `memory_weighting.py` — the
  `rescore()` floor guarantee was already fixed for sort order. Check the
  remaining edge cases: what happens when `hits` is empty, when every hit is
  `daily` tier, when `RETRIEVAL_FETCH_K` returns fewer hits than
  `RETRIEVAL_TOP_K` asks for, when two hits have an identical `final_score`
  (is the tiebreak deterministic?), when `authored_on` is a future date.
- `backend/app/services/chat.py` — the SSE stream. What happens if the client
  disconnects mid-stream? If the LLM call itself times out
  (`LLM_TIMEOUT_SECONDS`) versus returns a malformed chunk? Is there any path
  where an exception between `yield` calls leaves the HTTP response
  half-written in a way the frontend can't distinguish from a clean `done`?
- Alembic — `backend/alembic/versions/0001_initial.py`. Does it have a
  correct, tested `downgrade()`? Run `alembic downgrade -1` then
  `alembic upgrade head` against a real Postgres and confirm it's actually
  reversible, not just present.
- Rate limiting (`slowapi`, in-memory) — confirm this is still documented as
  a known single-replica limitation and hasn't silently become load-bearing
  for a security property it can't actually provide once someone deploys
  more than one backend replica.

### Frontend
- `frontend/lib/api.ts` — the typed client and SSE parser. What happens on a
  malformed SSE event, a `401` mid-session (does it redirect to login
  cleanly, or hang the UI in a broken state?), a network failure mid-stream?
- `frontend/components/ChatWindow.tsx` and `UploadPanel.tsx` — race
  conditions in the polling logic (`indexing` → `indexed`): what if the user
  navigates away and back, or uploads a second file before the first
  finishes polling? Any state that isn't cleaned up on unmount?
- `frontend/app/personas/[id]/page.tsx` — auth/ownership on the client side
  mirrors the backend's `get_owned_persona` check; confirm it actually
  redirects on a 404 rather than rendering a broken/empty state that implies
  the persona exists.

### Cross-cutting / production posture
- Dependency audit: `pip list --outdated` / check `requirements.txt` and
  `package-lock.json` against current CVE databases for anything with a
  known vulnerability, especially `python-jose` (has had algorithm-confusion
  CVEs historically — confirm the current pin and usage pattern in
  `security.py` aren't exposed to it).
- Confirm the Docker Compose healthchecks and `depends_on: condition:` chains
  actually prevent a real cold-start race (backend trying to migrate before
  Postgres is truly ready to accept connections, not just "container
  started").
- Re-check whether `COOKIE_SECURE`, `CORS_ORIGINS`, and the auth cookie's
  domain scoping are mutually consistent for the documented production
  topology (frontend and API on a shared registrable domain) — a
  misconfiguration here fails open or closed?

## Alignment check against the project's own stated goals

The README makes specific commitments. For each bug or gap you find, note
whether it's a generic software defect or whether it actually undermines one
of these — the latter is higher priority regardless of severity elsewhere:

- **"No text, embedding, or generation leaves the pod — architectural, not
  contractual."** Anything that could send data externally (a misconfigured
  `LLM_BASE_URL`, a missing egress restriction, a logging statement that
  writes memory content somewhere it shouldn't) is a violation of the
  product's core promise, not just a bug.
- **"The persona never answers a values question without its values in
  context"** (the core-value floor guarantee). Any edge case that defeats
  this silently is a product-integrity issue, not a cosmetic one.
- **Persona isolation is "structurally impossible" to bypass.** Any path that
  makes it merely "checked," rather than structurally enforced, is worth
  flagging even if you can't construct a working exploit.
- **Fail-closed configuration.** Any production-relevant setting that can
  silently default to something unsafe belongs in `_fail_closed`, per the
  standard `CONTRIBUTING.md` already sets for itself.

## Out of scope for this pass — flag, don't attempt

These are known, already-acknowledged gaps that need a product/architecture
decision, not a bug fix. Note their current state accurately but do not
design or implement them in this pass:
- Account succession / recovery model (no path today for an heir to gain
  access; `DELETE /auth/me` is unconditional, irreversible full erasure)
- Encryption at rest for Postgres/Qdrant volumes
- TLS termination / reverse proxy for multi-host production deployment
- Automated backup (`pg_dump` + Qdrant snapshot) scheduling

## Deliverable format

1. A short summary: what you actually ran (Docker stack up? tests? build?)
   versus what you only read.
2. A prioritized bug list. For each: file:line, what's actually wrong, how
   you confirmed it (command + real output, not paraphrase), and whether it
   touches one of the project's stated goals above.
3. Fixes as commits on a local branch, each scoped to one issue, with the
   real test output for that specific fix included in the commit body or
   your report — not asserted.
4. A final `pytest` run's actual summary line, and `npm run build`'s actual
   output, pasted verbatim.
5. Do not push. Hand back the branch name and a `git log --oneline` of what
   you added, and stop there.
