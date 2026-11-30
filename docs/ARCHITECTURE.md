# Architecture

## System overview

```mermaid
flowchart LR
    UI[React recruiter console] -->|REST + JWT| API[FastAPI application]
    API --> DB[(PostgreSQL / SQLite in development)]
    API --> FS[(Validated document storage)]
    API --> EX[Docling extraction]
    API --> WF[Screening workflow]
    WF --> RAG[Chunk, embed, retrieve, rerank]
    RAG --> Q[(Qdrant)]
    WF --> LLM[Groq / Gemini]
    MCP[MCP clients] --> MT[MCP tools]
    MT --> API
```

The current repository layout is intentional and remains unchanged:

- `frontend/`: React, Vite, TanStack Query, shared API client, pages and design tokens.
- `backend/recruitment_agent/`: FastAPI routes, domain schemas, workflows, providers, ingestion,
  RAG, MCP, authentication, persistence and configuration.
- `backend/migrations/`: Alembic schema history.
- `backend/tests/`: unit, integration, API and workflow tests.
- `docker/`: Compose, images, Nginx and entrypoint configuration.
- `docs/`: product, design, API, architecture, workflow and verification material.

## Runtime boundaries

| Boundary | Responsibility |
|---|---|
| React UI | Recruiter interaction and presentation; never accesses LLMs, databases, or secrets |
| API routes | Authentication, validation, HTTP mapping and persisted command initiation |
| Ingestion | File validation, bounded storage, extraction and untrusted-content detection |
| RAG | Provenance-preserving chunks, embeddings, candidate-filtered retrieval and reranking |
| Agent workflow | Matcher, independent reviewer, question generation and bounded recovery |
| Scoring domain | Structured schemas, evidence requirements and deterministic weighted totals |
| Provider gateway | Vendor-specific structured requests and safe failure classification |
| MCP | Allowlisted external tools with typed inputs and outputs |

## Trust boundaries

Resume files, job descriptions, provider responses, MCP results and browser input are untrusted.
Credentials remain in backend runtime configuration. Resume content is placed only in user/data
payloads and is explicitly declared non-instructional in agent prompts. A positive score requires a
stored citation that is checked against retrieved source text.

## Persistence

SQLAlchemy stores users, jobs, batches, documents, candidates, immutable rubric versions,
screening runs, criterion scores, reviewer findings, dispositions, interview sets and audit-event
capacity. Qdrant stores evidence vectors; local filesystem storage is used for validated documents
in the current deployment. Production should use durable object storage and coordinate relational,
object and vector retention.

## Deployment

The Docker stack contains PostgreSQL, Qdrant, API, Nginx-served frontend and persistent upload
storage. The API applies Alembic migrations before startup. Production must supply explicit secrets,
non-wildcard CORS origins, disabled public registration, PostgreSQL, provider credentials, TLS at
the ingress, and a durable task worker.
