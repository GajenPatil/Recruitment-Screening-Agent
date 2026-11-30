# Recruitment Screening Agent

An evidence-grounded recruitment screening application for the RiSE Agentic AI capstone. The
project includes a typed FastAPI service, secure resume ingestion, provenance-aware retrieval,
multi-agent scoring, MCP tools, and a responsive React operations console.

## Implemented modules

- Typed FastAPI application factory, health and readiness contracts.
- Validated environment configuration with production safety checks.
- Async SQLAlchemy foundation with user and audit models.
- JWT token creation/validation boundary and request correlation.
- Initial Alembic migration, Docker definitions and CI workflow.
- PDF/DOCX signature validation, bounded local storage and SHA-256 identity.
- Docling extraction with RapidOCR configuration and page/block provenance mapping.
- Prompt-injection detection that treats uploaded resumes as untrusted content.
- Authenticated job-linked upload batches with multi-file REST upload endpoints.
- Persisted batch/document states and background extraction with partial-failure handling.
- PostgreSQL entities for jobs, batches, resume documents and candidate profiles.
- Provenance-preserving evidence chunking with stable chunk identifiers.
- Sentence Transformer query/document adapter and Qdrant vector-store adapter.
- Candidate-filtered semantic retrieval, second-stage reranking and citation-bearing results.
- Retrieval evaluation utilities for recall@k and mean reciprocal rank.
- Versioned recruiter-editable rubrics with explicit immutable approval.
- AI-assisted job-description rubric drafts that remain editable and require recruiter approval.
- Groq-primary structured output gateway with a Gemini adapter and validated JSON-schema output.
- Evidence matcher, independent reviewer and interview-question workflows with bounded retries.
- Deterministic weighted totals and local rejection of unsupported citations.
- Persisted screening runs, deterministic ranked results and job shortlists.
- Background matcher/reviewer execution with criterion-level retrieval, citation verification,
  persisted scores and explicit provider-failure states.
- Live Sentence Transformer/Qdrant retrieval with cross-encoder reranking, candidate filters,
  recorded retrieval mode and a deterministic lexical fallback.
- Human-owned candidate dispositions stored separately from AI screening outputs.
- Structured interview-invite and rejection email drafts that are never sent automatically.
- Official MCP SDK v2 server exposing resume parsing, scoring and interview-question tools.
- Document Intelligence `extract_fields` client adapter with contract-test coverage.
- Responsive React/Vite console with JWT authentication, dashboard, live job/rubric management,
  resume batch upload/processing, candidate directory, workflow navigation, charts, dark mode
  and route-level empty states for the remaining operations screens.
- Production frontend image with Nginx SPA routing and Compose integration.
- Automated unit and API tests with a 70% coverage gate.

## Project layout

- `frontend/` contains the React interface and its Vite configuration.
- `backend/recruitment_agent/` contains the FastAPI API, screening workflow, and MCP services.
- `backend/migrations/` contains database migrations. `backend/tests/` contains backend tests.
- The repository root contains shared Docker and local development configuration.
- See [Product context](docs/PRODUCT.md) for recruiter workflows and [Design system](docs/DESIGN.md) for interface conventions.
- See [Project audit](docs/PROJECT_AUDIT.md), [Architecture](docs/ARCHITECTURE.md), and
  [Agent workflow](docs/AGENT_WORKFLOW.md) for verified behavior and production limitations.

## Local development

### Local evaluation results

On November 30, 2026, the combined suite passed 104 backend tests (74.02% coverage)
and 4 frontend tests. The backend total includes 25 synthetic upload evaluations with
explicit expected outputs.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run-tests.ps1
```

See the [test cases](docs/TEST_CASES.md) and [evaluation report](docs/EVALUATION_REPORT.md)
for the executed checks and limitations.

Requires Python 3.11–3.13. PostgreSQL is required outside tests.

```shell
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev,ingestion]"
copy .env.example .env
.venv/Scripts/python -m uvicorn recruitment_agent.app:app --app-dir backend --reload
```

Open `http://localhost:8000/docs`. Run checks with:

```shell
.venv/Scripts/python -m ruff check backend
.venv/Scripts/python -m mypy backend/recruitment_agent
.venv/Scripts/python -m pytest
```

Run the frontend separately with Node.js 22:

```shell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. Production frontend checks are `npm run build` and
`npm run test`.

### How screening scores are calculated

Each approved rubric criterion is scored from 0 to 100 against explicit anchors. Python computes
the final value as `sum(criterion score × approved weight / 100)` and rounds once to two decimal
places. A missing-evidence criterion receives zero while its weight remains in the denominator,
so gaps cannot inflate the total. Evidence coverage is reported separately as the percentage of
rubric weight backed by reviewer-verified quotations.

Only completed evaluations from the same job, rubric version, and screening mode are ranked.
Ties are resolved deterministically by candidate ID. Provider, retrieval, citation, or reviewer
failures remain visible as incomplete/provisional evaluations and are never ranked as zeros.
Blind mode redacts identity fields before retrieval and model calls. Candidate messages remain
drafts; the recruiter makes the final decision and sends any communication.

Apply the initial PostgreSQL migration with:

```shell
.venv/Scripts/python -m alembic -c backend/alembic.ini upgrade head
```

Docker configuration is grouped in `docker/`. From the repository root, after configuring
`.env`, run `docker compose --project-directory . -f docker/compose.yml up --build`. The API container
applies Alembic migrations before startup; PostgreSQL, Qdrant, API, web and persistent upload
storage are included. Docker is not available in the current development environment, so the
Compose stack has not been executed here, though its YAML and dependency conditions were
validated locally.

Docling DOCX extraction has been exercised locally. PDF/OCR is configured through RapidOCR,
but a model-backed image-only PDF smoke test has not yet run. The Qdrant adapter has been
exercised against Qdrant's in-memory engine, but retrieval quality has not yet been measured on
the labeled benchmark. Cloud provider calls have not run because no API credentials were
supplied; deterministic test doubles verify orchestration without inventing provider results.
The Document Intelligence adapter is contract-tested against a fake MCP peer; a live integration
is not claimed. Authentication, dashboard, job/rubric management, resume upload and candidate
directory, screening, shortlist, comparison, interview preparation, analytics and
safe runtime settings screens are implemented with REST-backed data. Advanced features, live cloud
provider validation, durable queue infrastructure, and full labeled retrieval/scoring evaluations
remain subsequent modules.
