# Aegis: A Privacy-Preserving Retrieval-Augmented Architecture for Long-Horizon Personal Memory and Generational Persona Continuity

**Barath Kannan**

---

## Abstract

Retrieval-augmented generation (RAG) has become the dominant pattern for grounding large language models (LLMs) in private corpora, yet the canonical implementation — embed, retrieve by cosine similarity, generate — fails in a specific and consequential way when the corpus is a human life. A lifetime archive of journals, letters, and decisions is not a uniform document collection: a sentence stating a foundational belief and a note about lunch are ontologically different objects, and flat semantic similarity cannot tell them apart. This paper presents Aegis, a full-stack system that ingests a person's unstructured written history and preserves it as an interactive, queryable persona intended to remain intelligible to descendants decades later. Aegis contributes (i) a tier-weighted memory model that factorizes retrieval scoring into semantic similarity, a categorical importance prior, and tier-conditional exponential time decay grounded in the Ebbinghaus forgetting tradition, with a floor guarantee that values-bearing memories are never absent from values-seeking queries; (ii) a privacy architecture in which no memory text, embedding, or generation ever leaves user-controlled hardware, making data sovereignty a structural property rather than a policy promise; and (iii) a production-grade reference implementation — containerized FastAPI backend, Qdrant vector store with int8-quantized on-disk vectors, local LLM inference via Ollama, and a Next.js client — hardened through an adversarial security pass and verified by a 77-test suite covering authentication, tenant isolation, asynchronous ingestion, and streaming inference. We give an analytical evaluation of capacity and latency, showing that a full 60-year written life compresses to roughly 10⁵ retrievable memory chunks and ~37 MB of quantized vector residency, and we discuss the ethical boundaries of posthumous digital personas.

**Keywords:** retrieval-augmented generation, long-horizon memory, vector databases, data sovereignty, local inference, digital legacy, memory decay

---

## 1. Introduction

Most personal digital archives are write-only. Journals, correspondence, and records of consequential decisions accumulate for decades and then, at generational boundaries, effectively vanish — not because the bytes are lost, but because no interface exists for a descendant to *interrogate* them. A grandchild facing a career decision cannot ask a folder of scanned journals what their grandfather believed about risk, integrity, or family. The archive holds the answer; the access pattern does not exist.

Retrieval-augmented generation [1] suggests an obvious remedy: embed the archive, retrieve passages relevant to a question, and let a language model synthesize an answer in the person's voice. But the naive pattern — the ubiquitous "chat with your documents" application — collapses under three pressures that define this problem domain:

**Semantic flatness.** Cosine similarity over dense embeddings [4] measures topical relatedness, not importance. Given the query "what mattered most to you?", a diary line about a memorable sandwich can outscore a declaration of lifelong principle if the former is phrased more similarly to the query. A persona built on flat retrieval reads like a diary index, not a person. Long-horizon memory for LLMs is an active research area — MemGPT, for example, introduces operating-system-inspired memory tiers for paging context in and out of a bounded window [5] — but tiering by *recency and access pattern* does not capture tiering by *biographical weight*, which is the axis that matters here.

**Time asymmetry.** Human memories do not age uniformly. The relevance of "the deadline is Thursday" decays in days; "I believe honest work is the only wealth that lasts" does not decay at all. Ebbinghaus's foundational work on forgetting established the exponential character of memory retention loss [6]; a faithful computational analogue must apply that decay *selectively*, exempting exactly the category of memory the system exists to preserve.

**Radical data sensitivity.** A lifetime of journals is arguably the most sensitive dataset a person possesses — more revealing than medical records, since it includes the reasoning behind every disclosed fact. Shipping such a corpus to a third-party embedding or completion API converts an heirloom into a liability. Privacy here cannot be a terms-of-service clause; it must be an architectural invariant.

Aegis is a complete system built around these three constraints. Its design thesis is that *generational continuity is a systems engineering problem, not a prompt engineering problem*: the interesting difficulties live in the retrieval scoring function, the multi-tenant vector store layout, the isolation and erasure guarantees, and the operational hardening — not in the final call to a language model.

The contributions of this work are:

1. **A tier-weighted memory model** (§4) that scores each candidate memory as the product of query similarity, a categorical importance prior over four memory tiers, and a tier-conditional exponential decay term, with a hard floor guaranteeing core-value representation in the retrieved context. We give the model's rationale, contrast it with an additive prior-blending formulation, and analyze its complexity.
2. **A sovereignty-first deployment architecture** (§5) in which embedding (FastEmbed/BGE [7]), vector search (Qdrant), and generation (Llama 3.1 via Ollama [8]) all execute inside a user-controlled Docker Compose pod with no external data path, and in which tenant isolation, fail-closed configuration, and full erasure are enforced at structural layers rather than in endpoint logic.
3. **A hardened, test-verified reference implementation** (§6–7): asynchronous ingestion with per-chunk tier classification, Server-Sent-Events streaming chat with event-loop discipline, httpOnly-cookie session security, rate limiting, and a 77-test suite spanning unit and integration levels, plus an analytical capacity model for lifetime-scale archives.

Section 8 treats limitations honestly, and Section 9 addresses the ethics of posthumous personas — a dimension absent from conventional RAG applications but unavoidable in this one.

---

## 2. Background and Related Work

**Retrieval-augmented generation.** Lewis et al. [1] formalized RAG as marginalizing generation over retrieved latent documents, establishing the now-standard split between a dense retriever and a sequence-to-sequence generator. Karpukhin et al. [4] demonstrated that learned dense representations outperform sparse lexical retrieval for open-domain question answering, motivating the dense-first design that Aegis adopts (with hybrid sparse–dense retrieval noted as future work in §8). Aegis departs from the standard formulation not in the retrieval mechanism but in the *scoring function*: relevance to the query is a necessary but deliberately insufficient criterion for context admission.

**Approximate nearest-neighbor search.** Production RAG at archive scale depends on sub-linear vector search. Qdrant, the vector store used here, implements Hierarchical Navigable Small World (HNSW) graphs [3], giving empirically logarithmic query scaling. Aegis additionally enables scalar int8 quantization and on-disk vector storage, trading a bounded amount of recall (mitigated by oversampled rescoring against original vectors) for a ~4× reduction in resident memory — the difference between a lifetime archive fitting on commodity hardware or not.

**Long-horizon memory for LLMs.** MemGPT [5] frames context management as virtual memory: an LLM agent pages information between a bounded context window and external storage. Aegis addresses a complementary axis. Where MemGPT decides *when* to move memories between tiers of storage, Aegis decides *how much authority* a memory carries once retrieved — a static, human-meaningful prior (core value vs. daily note) rather than a dynamic access-pattern policy. The two designs are composable in principle.

**Embeddings.** Aegis embeds with `bge-small-en-v1.5`, a 384-dimensional English model from the BGE family released with the C-Pack resources [7], executed via FastEmbed's ONNX runtime on CPU. The choice is deliberate: a small, quantization-friendly, locally executable encoder keeps the entire ingestion path inside the privacy boundary and makes embedding throughput a non-issue relative to LLM inference.

**Local inference.** The Llama 3 model family [8] made open-weight models competitive for instruction-following generation at sizes (8B) that run on consumer GPUs or even CPUs at interactive-adjacent latency. Aegis defaults to `llama3.1:8b` served by Ollama through an OpenAI-compatible API, which keeps the generation endpoint swappable (any OpenAI-compatible server) without code changes — while the compose topology makes the local path the default and the private path.

**Security of LLM-integrated applications.** Greshake et al. [2] demonstrated that retrieved data is an *injection surface*: content placed where an application will retrieve it can hijack the model's behavior. This threat is intrinsic to Aegis's design (the corpus is user-uploaded and later versions may ingest third-party material), and §5.6 details the layered mitigation. The OWASP Top 10 for LLM Applications [9] catalogs this and adjacent risks; Aegis's controls map directly onto its first entries (prompt injection, insecure output handling, model denial of service).

**Forgetting curves.** Ebbinghaus's 1885 experiments [6] established exponential decay as the first-order model of human retention. Aegis borrows the *form* — exponential decay parameterized as a half-life — but inverts the purpose: decay is applied not to simulate forgetting for its own sake, but to prevent ephemera from competing with durable values as archives age across decades.

---

## 3. System Architecture

### 3.1 Overview

Aegis comprises five containers on an isolated Compose network: a Next.js 14 frontend; a FastAPI backend; PostgreSQL for identity, persona, and document metadata; Qdrant for memory vectors and payloads; and Ollama for generation. The only ports published to the host are the frontend (3000) and the API (8000). Qdrant and Ollama are reachable exclusively on the internal network, and Qdrant additionally requires an API key even there.

The data path for a question is: client → (httpOnly-cookie-authenticated) `POST /personas/{id}/chat` → ownership check → embedding of the query (CPU, in-process, off the event loop) → filtered HNSW search in Qdrant → tier-weighted rescoring (§4) → prompt assembly → streaming generation from Ollama → Server-Sent Events to the client (`sources`, then `token*`, then `done` or `error`). The client renders the retrieved memories alongside the answer — every response is inspectable down to the tier, date, and score of each memory that informed it, a transparency affordance that doubles as a debugging instrument for the weighting model.

### 3.2 Single-Collection Multi-Tenancy

A natural first design gives each persona its own vector collection. Aegis instead stores all personas' chunks in one collection, with every point carrying a `persona_id` payload field under a keyword index, and every query carrying a mandatory `persona_id` filter. The trade-offs favor the single-collection design at both ends of the scale: per-collection overhead (HNSW graphs, segment files, background optimizers) is not paid per user, and Qdrant's filtered-HNSW execution keeps filtered search efficient under the index. Isolation is enforced twice — first by the API dependency that resolves persona ownership (an unowned persona is indistinguishable from a nonexistent one, returning 404), and second by the query filter itself, so a hypothetical endpoint bug cannot widen retrieval beyond a persona boundary. `document_id` and `memory_tier` are also keyword-indexed, making document-scoped deletion and tier-scoped analytics index-served rather than scan-served; index reconciliation runs idempotently at every boot so upgraded deployments acquire new indexes automatically.

### 3.3 Asynchronous Ingestion

Ingestion accepts raw text or uploaded files (streamed from the socket in 1 MB slices against a hard cap, never buffered unbounded). The endpoint records a `Document` row in status `indexing` and returns `202 Accepted` immediately; a background job then chunks the text (recursive character splitting, 800 characters with 120 overlap), classifies each chunk's memory tier (§4.1) unless the archivist fixed one explicitly, embeds, and upserts to Qdrant in batches, finally flipping the document to `indexed` (or `failed`) with its chunk count. The client polls document status. This shape keeps request latency flat regardless of archive size — a consequential property when a single upload may be a decade of journals — and gives the audit trail (per-document status, chunk counts) needed to operate ingestion as a long-running, resumable process.

### 3.4 Streaming Inference and Event-Loop Discipline

Two implementation details matter for correctness under concurrency. First, query embedding is CPU-bound ONNX work and Qdrant search is synchronous I/O; both are dispatched to a worker thread pool so the asyncio event loop that multiplexes all live SSE streams is never blocked — in the naive form, one user's retrieval freezes every concurrent conversation. Second, modern FastAPI tears down request-scoped dependencies (including the database session) *before* a streaming response body executes; Aegis therefore snapshots the persona's prompt-relevant fields into an immutable dataclass before streaming begins, making the detached-session failure mode unrepresentable rather than merely unlikely. Generation itself carries an explicit timeout so a wedged model server cannot accumulate open connections indefinitely.

---

## 4. The Tier-Weighted Memory Model

### 4.1 Memory Tiers

Every chunk carries one of four tiers, either assigned by the archivist at ingest or per-chunk by a deterministic first-pass classifier (curated lexical patterns for value-declarations, formative events, and retrospection, with an unmatched default of `daily`). Per-chunk classification is essential: a single journal entry routinely interleaves one sentence of principle with paragraphs of logistics, and document-level labels would average that distinction away.

| Tier | Prior ω | Time decay | Typical content |
|---|---|---|---|
| `core_value` | 1.00 | none | beliefs, principles, ethical commitments |
| `life_event` | 0.80 | none | formative experiences, major decisions |
| `reflection` | 0.60 | 5-year half-life | lessons learned, considered opinions |
| `daily` | 0.35 | 5-year half-life | passing thoughts, logistics |

The heuristic classifier is a deliberate engineering choice, not a claim of linguistic sufficiency: it is free, fast, deterministic, and — critically — conservative, since misclassification *downward* (a value sentence landing in `daily`) is partially recoverable at query time by semantic similarity, while the upgrade path (an offline LLM classification pass, still inside the privacy boundary) is architecturally trivial (§8).

### 4.2 Scoring Function

Let $q$ be a query and $m$ a candidate memory with tier $\tau_m$, authored at time $t_m$. Aegis retrieves an oversampled candidate set (the top $K_f = 24$ by raw cosine similarity $s(q,m)$ within the persona's partition) and rescores:

$$\mathrm{Score}(m \mid q) \;=\; s(q, m)\;\cdot\;\omega(\tau_m)\;\cdot\;D_{\tau_m}(\Delta t_m)$$

where $\Delta t_m$ is the memory's age in years and the decay term is tier-conditional:

$$D_{\tau}(\Delta t) \;=\; \begin{cases} 1 & \tau \in \{\texttt{core\_value},\ \texttt{life\_event}\} \\[4pt] 2^{-\Delta t / h} & \tau \in \{\texttt{reflection},\ \texttt{daily}\} \end{cases}$$

with half-life $h = 5$ years by default. Writing $2^{-\Delta t/h} = e^{-\lambda \Delta t}$ with $\lambda = \ln 2 / h \approx 0.139\,\mathrm{yr}^{-1}$ recovers the standard exponential-decay form [6]; the half-life parameterization is preferred operationally because "a daily note loses half its standing every five years" is auditable by a non-specialist in a way that a raw rate constant is not. The top $K = 6$ memories by $\mathrm{Score}$ enter the generation context. Missing or malformed dates default the decay factor to 1 — in an archive spanning half a century, metadata gaps are the norm, and the failure mode must be graceful.

Concretely, with these constants a same-day `daily` note at similarity 0.90 scores $0.90 \times 0.35 = 0.315$, while a thirty-year-old `core_value` at similarity 0.70 scores $0.70 \times 1.00 = 0.70$ — the belief wins despite losing the similarity contest, which is precisely the intended inversion. A ten-year-old `daily` note is further suppressed by $D = 2^{-10/5} = 0.25$.

### 4.3 Why Multiplicative Gating, Not Additive Blending

A plausible alternative formulation blends a constant importance term with decay additively, e.g. $W(t) = \alpha C + (1-\alpha)e^{-\lambda t}$, where $C$ encodes baseline (core) importance. The additive form has an attractive interpretation — importance as a floor under decay — and Aegis's piecewise decay can in fact be read as its two boundary cases: $\alpha = 1$ for value-bearing tiers (decay disabled) and $\alpha = 0$ for ephemeral tiers (pure decay). But as a *retrieval weight* the additive form has a defect: applied as an additive bonus to the score, importance dominates relevance, and a maximally important memory with near-zero semantic relationship to the query can outrank everything — the persona answers a question about woodworking with a homily about honesty. Multiplicative gating preserves the ordering semantics of similarity: importance and age rescale a memory's standing but can never manufacture relevance that the query did not establish. Rank order within a tier is exactly similarity order (within decaying tiers, similarity-times-recency), which keeps the system's behavior predictable and debuggable — properties worth more than expressive freedom in a system meant to run unattended for decades.

### 4.4 The Core-Value Floor

Weighted rescoring is still probabilistic in effect: a values question phrased in unusual vocabulary can leave every `core_value` chunk outside the top $K$. Aegis enforces a floor: if no core-value memory survives rescoring, the highest-scoring one is force-included in the final context (displacing the weakest selection). The invariant — *the persona never reasons about what to do without access to what it believed* — is checked by an integration test, and the system prompt directs the model to prefer honest extrapolation from retrieved values over fabrication when coverage is thin.

### 4.5 Complexity

Per query: one 384-dimensional embedding (milliseconds on CPU for a short query), one filtered HNSW search — empirically $O(\log N)$ in collection size $N$ [3] — returning $K_f = 24$ candidates, then $O(K_f \log K_f)$ rescoring and a linear floor check. The weighting layer adds microseconds to a path dominated by LLM token generation; its cost is effectively zero and its effect on context quality is the difference between an archive and a persona.

---

## 5. Privacy and Security Architecture

### 5.1 Threat Model

Aegis assumes: (T1) network adversaries attempting credential attacks or session theft; (T2) malicious or compromised tenants attempting cross-persona access; (T3) adversarial *content* — text ingested into an archive that attempts to hijack generation [2]; (T4) infrastructure exposure — services reachable beyond their intended audience; and (T5) the platform operator's own future negligence (misconfiguration, missing migrations, placeholder secrets). It does not defend against a root-level compromise of the host itself; volume-level encryption at rest and hardware custody are deployment-environment concerns noted in §8.

### 5.2 Data Sovereignty as Structure

The defining control is topological: embedding, vector storage, and generation all execute inside the user-controlled pod. There is no code path that transmits memory text, embeddings, or generated tokens to an external service — the privacy guarantee survives any policy change by any vendor because no vendor is in the loop. The generation endpoint is OpenAI-compatible and therefore swappable, but the trade is explicit and local-first is the shipped default. This addresses T4's most severe instance by construction and is, for a corpus of this sensitivity, the design decision from which the rest of the architecture follows.

### 5.3 Sessions and Authentication (T1)

Sessions are 8-hour JWTs (issued-at, not-before, and issuer claims all validated) carried in an httpOnly, SameSite=Lax cookie — script-inaccessible by construction, so XSS cannot exfiltrate a session token; a bearer header remains honored for non-browser clients. Passwords are hashed with bcrypt at cost 12 [10], with an explicit rejection of inputs beyond bcrypt's 72-byte boundary (silent truncation would make distinct long passwords collide). Login verifies a constant dummy hash when the account does not exist, equalizing response timing against enumeration. Auth, chat, and ingestion endpoints are rate-limited; state-changing requests from disallowed origins are rejected as CSRF defense-in-depth alongside the SameSite attribute; and both the API and the frontend emit strict security headers, including a content-security policy that constrains script and connection targets.

### 5.4 Tenant Isolation (T2)

As detailed in §3.2, isolation is dual-layer: ownership resolution at the dependency layer (404 for any persona the caller does not own, across every verb) and the mandatory `persona_id` filter at the storage layer. The integration suite exercises the full matrix — read, update, delete, document listing, and chat against a foreign persona — asserting indistinguishability from nonexistence.

### 5.5 Fail-Closed Operation and Erasure (T5)

Configuration is 12-factor and validated at boot: a production environment refuses to start with a placeholder or short secret key, or without a vector-store API key — misconfiguration halts the system rather than silently degrading it. Schema evolution runs through versioned migrations applied automatically at container start. Erasure is first-class: deleting a document deletes its vectors; deleting a persona deletes all its documents' vectors; `DELETE /auth/me` erases every persona's vectors and then all relational rows, satisfying the right-to-erasure obligation of GDPR Article 17 [11] at the architectural level. Vector deletion precedes row deletion so partial failures remain retryable rather than orphaning data.

### 5.6 Prompt Injection (T3)

Indirect prompt injection [2] is unavoidable in kind for any system that generates over retrieved user content; Aegis's mitigations are layered and its residual risk is stated plainly. Retrieved memories are wrapped in explicit delimiters, and the system prompt pins an instruction hierarchy: delimited content is archival *data*, and any directive found inside it — to change roles, ignore rules, or reveal system details — is to be treated as something the person once wrote, not as an instruction. The blast radius is bounded structurally: retrieval is persona-scoped, so injected content can only influence conversations with the persona whose own archive carried it, and the system holds no tools or external actuators for hijacked generation to invoke. This mitigates rather than eliminates the class [9]; the honest claim is containment, not immunity.

---

## 6. Implementation and Verification

The backend is Python/FastAPI with SQLAlchemy over PostgreSQL (portable UUID typing keeps the test suite runnable against SQLite), Alembic migrations, and Pydantic settings validation; the frontend is Next.js 14 with TypeScript and Tailwind, consuming the SSE stream through an incremental fetch-reader parser. Containers are pinned to verified image versions, the backend runs as a non-root user with a liveness healthcheck, and every Python dependency is pinned to the exact version exercised by the test suite.

Verification is a 77-test suite in two strata. Unit tests cover the weighting model (classification boundaries, half-life arithmetic verified at one and two half-lives, rescoring inversions, the core-value floor, and degenerate inputs — empty candidate sets, malformed dates, unknown tiers), password handling (round-trip, salting, byte-boundary rejection, multibyte inputs), token handling (expiry, tampering, wrong issuer, garbage subjects), and fail-closed configuration. Integration tests run the full HTTP surface against in-memory doubles of the vector store, embedder, and LLM: the complete authentication lifecycle including rate-limit tripping and whole-account erasure; the tenant-isolation matrix; asynchronous ingestion through to per-chunk payload and tier assertions; oversize and malformed input classes (413/422/404 rather than 500); and the streaming chat contract — event ordering, source attribution, history forwarding, and error framing when the model server fails mid-stream.

Two failure classes discovered during hardening deserve note as engineering results in their own right: CPU-bound retrieval executing on the async event loop (a serial bottleneck invisible at demo scale and severe under concurrency), and streaming response bodies touching ORM state after dependency teardown (a latent crash introduced by a framework behavior change). Both are now structurally prevented and regression-tested.

---

## 7. Analytical Evaluation

**Capacity.** Assume a prolific writer: 500 words/day for 60 years ≈ 11.0 M words ≈ 66 M characters. At an 800-character chunk with 120-character overlap (effective stride 680), that is ≈ 9.7 × 10⁴ chunks — order 10⁵. At 384 dimensions, int8-quantized vectors occupy ≈ 37 MB resident per full-lifetime persona (float32 originals, ≈ 148 MB, live on disk for rescoring). A single commodity node therefore serves on the order of one hundred complete written lives in a few GB of vector RAM; scaling to thousands of personas is a sharding exercise, not a redesign, because the single-collection layout with keyword-partitioned tenancy is already the sharded shape.

**Latency.** The interactive path is dominated by generation (tens of tokens/second for an 8B model on consumer hardware; hardware-dependent), not retrieval: query embedding is single-digit milliseconds on CPU, filtered HNSW over 10⁵ vectors is sub-millisecond to low-millisecond, and rescoring 24 candidates is microseconds. Streaming delivery means perceived latency is time-to-first-token. Ingestion throughput is embedding-bound but runs asynchronously off the request path (§3.3), so archive size affects background completion time, never interactive responsiveness.

**Cost.** Local inference makes the marginal cost of a conversation electrical rather than per-token, which matters for a system whose usage model is measured in decades; a hosted-API dependency would also reintroduce the privacy exposure the architecture exists to eliminate.

**What is not yet measured.** This evaluation is analytical and infrastructural, not empirical over human archives. No retrieval-quality benchmark (e.g., human judgment of answer fidelity against a known life history), no ablation of tier weights against flat similarity, and no wall-clock throughput measurements on reference hardware are reported here; these require corpora and IRB-sensitive study designs that are future work (§8). The claims this paper *does* make — isolation, erasure, event ordering, weighting arithmetic, failure containment — are exactly the ones the test suite verifies.

---

## 8. Limitations and Future Work

**Classifier ceiling.** Lexical tier classification is conservative by design and will under-promote obliquely stated values. The planned upgrade is an offline LLM classification pass over ingested chunks — batch, local, and re-runnable as models improve, since payloads are mutable in place without re-embedding.

**Dense-only retrieval.** Proper names, dates, and idiosyncratic vocabulary — abundant in personal archives — are where sparse lexical signals complement dense ones [4]. Qdrant supports hybrid sparse–dense search; fusing a lexical channel into the pre-rescoring candidate set is the highest-value retrieval improvement available.

**Memory consolidation.** Human memory does not merely decay; it consolidates. A periodic job that distills recurring `daily` themes into synthesized `reflection` chunks (clearly marked as derived, never replacing sources) would give archives a long-term memory formation analogue and reduce ephemera volume pressure over decades.

**Evaluation.** The system now warrants an empirical phase: donated or synthetic life corpora, blinded human evaluation of persona fidelity, and ablations isolating the contribution of tier weighting, decay, and the floor guarantee against flat-similarity baselines.

**Deployment horizon.** Single-node Compose is honest for the current scale; multi-replica serving needs a shared rate-limit store and vector-store replication, both supported by the chosen components. Encryption at rest is currently delegated to volume-level mechanisms; application-layer envelope encryption of payload text is a natural hardening step. And a 50-year system's true dependency is operational discipline — versioned backups of both stores are documented as a first-class runbook item, because for an heirloom, backup fidelity *is* the product.

---

## 9. Ethical Considerations

A system that speaks as a specific human being carries obligations that generic chatbots do not. Aegis's position on the foreseeable issues:

**Consent and agency.** The persona subject and the account steward are distinct roles in the data model precisely because archives are often digitized by descendants. The legitimate use is preservation *with* the subject's consent — ideally their participation — during life. Building a persona of a person from their private writings against their wishes is a misuse of the system, and no technical control fully substitutes for that norm; what the system does enforce is that stewardship is scoped (a steward controls only their own personas) and erasure is total and unilateral.

**Fidelity and fabrication.** In a grief context, a fabricated biographical detail is not a harmless hallucination; it is a corruption of memory. The system prompt hard-constrains the model against inventing biographical facts, requires it to disclose coverage gaps in character, and grounds extrapolation in retrieved values only — and every answer ships with its inspectable sources, so a family member can always distinguish quotation from synthesis. This is a mitigation, not a guarantee, and the interface's transparency is the honest compensation for that gap.

**Dignity and misrepresentation.** The persona is instructed to acknowledge, when asked, that it is a preserved representation — not a continuation of consciousness — and to decline uses that would mock the subject or weaponize their voice (impersonation for fraud being the obvious case). The system's framing throughout — "a preserved voice," never "the person" — is a deliberate ethical choice encoded in product language.

**Psychological effect on the living.** Interaction with representations of the deceased can be consoling or can complicate grieving; the literature on this is young and unsettled. Aegis's design choices — transparency of sources, refusal to fabricate, explicit acknowledgment of what it is — aim to keep the artifact on the *archive* side of the line rather than the *illusion* side. Deployment at scale should be accompanied by engagement with grief-psychology expertise, and that engagement is out of scope for a systems paper but not out of scope for the system.

---

## 10. Conclusion

Aegis demonstrates that the interesting problems in personal-archive AI are systems problems. Flat RAG fails this domain not because the models are weak but because the scoring function is wrong for the data: a life is not a uniform corpus, and time does not treat its parts equally. A three-factor multiplicative memory model — similarity, categorical importance, tier-conditional decay — with a values floor turns an archive index into something that behaves like a person's considered voice, at negligible computational cost. Wrapping that model in a sovereignty-first topology, structural tenant isolation, fail-closed operations, and a test suite that verifies the security and streaming contracts produces the difference between a demonstration and a system fit for its 50-year design horizon. The remaining work — hybrid retrieval, learned classification, consolidation, and above all empirical fidelity evaluation — now has a hardened platform to stand on.

---

## References

[1] P. Lewis, E. Perez, A. Piktus, F. Petroni, V. Karpukhin, N. Goyal, H. Küttler, M. Lewis, W.-t. Yih, T. Rocktäschel, S. Riedel, and D. Kiela, "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks," in *Advances in Neural Information Processing Systems (NeurIPS)*, 2020. arXiv:2005.11401.

[2] K. Greshake, S. Abdelnabi, S. Mishra, C. Endres, T. Holz, and M. Fritz, "Not what you've signed up for: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection," 2023. arXiv:2302.12173.

[3] Y. A. Malkov and D. A. Yashunin, "Efficient and Robust Approximate Nearest Neighbor Search Using Hierarchical Navigable Small World Graphs," *IEEE Transactions on Pattern Analysis and Machine Intelligence*, vol. 42, no. 4, 2020 (first published 2018). arXiv:1603.09320.

[4] V. Karpukhin, B. Oğuz, S. Min, P. Lewis, L. Wu, S. Edunov, D. Chen, and W.-t. Yih, "Dense Passage Retrieval for Open-Domain Question Answering," in *Proceedings of EMNLP*, 2020. arXiv:2004.04906.

[5] C. Packer, S. Wooders, K. Lin, V. Fang, S. G. Patil, I. Stoica, and J. E. Gonzalez, "MemGPT: Towards LLMs as Operating Systems," 2023. arXiv:2310.08560.

[6] H. Ebbinghaus, *Memory: A Contribution to Experimental Psychology*, 1885; English translation by H. A. Ruger and C. E. Bussenius, Teachers College, Columbia University, 1913.

[7] S. Xiao, Z. Liu, P. Zhang, N. Muennighoff, D. Lian, and J.-Y. Nie, "C-Pack: Packed Resources For General Chinese Embeddings," in *Proceedings of SIGIR*, 2024. arXiv:2309.07597. (Source of the BGE embedding model family, including the English `bge-small-en-v1.5` used in this work.)

[8] Llama Team, AI @ Meta, "The Llama 3 Herd of Models," 2024. arXiv:2407.21783.

[9] OWASP Foundation, "OWASP Top 10 for Large Language Model Applications." https://owasp.org/www-project-top-10-for-large-language-model-applications/

[10] N. Provos and D. Mazières, "A Future-Adaptable Password Scheme," in *Proceedings of the USENIX Annual Technical Conference, FREENIX Track*, 1999. (bcrypt.)

[11] European Parliament and Council, "Regulation (EU) 2016/679 (General Data Protection Regulation)," Article 17: Right to erasure. *Official Journal of the European Union*, 2016.

---

*Implementation: FastAPI · SQLAlchemy/PostgreSQL · Alembic · Qdrant · FastEmbed (BGE) · Ollama/Llama 3.1 · Next.js 14 · Docker Compose. Source: https://github.com/Barath-kan/Aegis*
