# Low-Level Design

## System context

```mermaid
flowchart LR
  UI[React web app] -->|REST/JSON| API[FastAPI]
  EXT[External MCP host] --> MCP[MCP server]
  MCP --> APP[Application services]
  API --> APP
  APP --> DB[(PostgreSQL)]
  APP --> OBJ[(Object storage)]
  APP --> VDB[(Qdrant)]
  APP --> WORKER[Background worker]
  WORKER --> DOC[Docling/OCR]
  WORKER --> CREW[CrewAI workflow]
  CREW --> LLM[Provider gateway]
  APP --> DIMCP[Document Intelligence MCP adapter]
```

## Module boundaries

| Module | Responsibility | Must not do |
|---|---|---|
| API | HTTP validation, authorization, response mapping | Contain agent or database business rules |
| Application | Use-case orchestration and transactions | Depend on a concrete LLM vendor |
| Domain | State, policies and deterministic calculations | Perform network or storage I/O |
| Extraction | Docling/OCR and provenance mapping | Score candidates |
| RAG | Chunk, embed, index, retrieve and rerank | Make hiring decisions |
| Agents | Typed parser/matcher/reviewer/question workflows | Accept resume instructions as commands |
| Providers | Groq/Gemini adapters | Leak provider response formats upward |
| Integrations | MCP and other external adapters | Claim an unavailable service is live |
| Worker | Durable task execution and retries | Run unbounded loops |
| Web | Presentation and REST client | Access an LLM, database or vector store directly |

## Screening sequence

```mermaid
sequenceDiagram
  actor R as Recruiter
  participant API as FastAPI
  participant W as Worker
  participant X as Extractor
  participant Q as Qdrant
  participant M as Matcher
  participant V as Reviewer
  participant DB as PostgreSQL

  R->>API: Start screening(job, rubric, candidates)
  API->>DB: Persist versioned run
  API-->>R: 202 + run_id
  API->>W: Enqueue run
  loop each candidate
    W->>X: Ensure structured profile
    W->>Q: Retrieve evidence per criterion
    W->>M: Propose evidence-backed scores
    W->>V: Validate citations and scoring
    alt invalid and retry available
      V-->>M: Bounded correction request
    else accepted or human review
      W->>DB: Persist criteria, evidence and findings
    end
  end
  W->>DB: Deterministic totals and final run state
```

## Agent state

`CREATED -> PARSING -> PARSED -> INDEXING -> READY -> MATCHING -> REVIEWING -> COMPLETED`

Any active state can enter `FAILED` or `NEEDS_HUMAN_REVIEW`. A completed screening result
does not set a hiring disposition. Agent calls have configured timeouts, retry limits and
maximum steps.

## Data rules

- Approved job and rubric versions are immutable after a run starts.
- Criterion scores store the evidence set, matcher output and reviewer disposition.
- Weighted totals use decimal arithmetic in the domain layer, never an LLM calculation.
- Candidate disposition records require an authenticated human actor.
- Fairness groups are accepted only from authorized, explicit data; they are not inferred.
- Deletion cascades through relational, object and vector storage and emits an audit event.

## RAG

- Chunk by document structure with bounded token overlap.
- Preserve document, page, block and character offsets on every chunk.
- Use Sentence Transformers embeddings and Qdrant metadata filters.
- Retrieve per rubric criterion, then rerank before agent context assembly.
- Separate resume text from system prompts using typed content envelopes.
- Evaluate recall@k, MRR/nDCG where appropriate, and citation support.

The implementation uses the information-retrieval-specific `encode_document` and
`encode_query` paths, cosine vectors in Qdrant, candidate ID filters, and a configurable
CrossEncoder second stage. Deterministic in-memory adapters support tests without making model
quality claims.

## Provider gateway

The gateway exposes structured completion and embedding-neutral interfaces. Groq is the
default generative provider; Gemini is selected by configuration for complex reasoning. Provider
errors map to stable internal categories: authentication, rate limit, timeout, invalid output,
content rejection and unavailable.

## Security

- JWT access and refresh tokens with short access lifetime and rotation-ready token IDs.
- Role checks at application boundaries; resource-level checks on jobs and candidates.
- MIME signature validation, filename normalization, file/page/size limits and quarantine.
- Parameterized SQL through SQLAlchemy.
- CSP and secure cookie guidance for deployed UI.
- Secret and PII redaction in logs/traces.
- Audit events for authentication, rubric approval, screening and dispositions.

## Latency and cost targets

Targets are provisional until measured: health endpoints under 250 ms, ordinary metadata API
calls under 500 ms p95, search under 2 seconds p95, and visible progress for all long-running
work. Each LLM operation records tokens, model, duration and estimated cost.

## Error strategy

Errors use `{error: {code, message, request_id, fields?}}`. Retriable external failures use
bounded exponential backoff with jitter. Validation and authorization failures are never
retried. Partial batch failures do not discard successful candidates.
