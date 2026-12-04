# RecruitAI · Recruitment Screening Agent

**Screen resumes against a job rubric. Review the evidence. Make the hiring decision.**

RecruitAI is a RiSE Agentic AI capstone project for recruiters. It brings job and
rubric management, resume intake, evidence-backed screening, shortlisting,
candidate comparison, and interview preparation into one workspace.

**Python · FastAPI · React · Vite · PostgreSQL · Qdrant · Groq/Gemini · MCP**

[Features](#implemented-features) · [Workflow](#project-workflow) ·
[Setup](#installation-on-windows) · [Testing](#testing-and-evaluation) ·
[Documentation](#technical-documentation)

## Problem and objective

Recruiters need to compare many resumes against the same job requirements and
understand what supports each evaluation. RecruitAI structures the process around
approved rubric versions, cited resume evidence, and recruiter-owned decisions.

## Implemented features

| Area | What you can do |
|---|---|
| Dashboard and analytics | Inspect candidate pipeline counts and screening activity |
| Jobs and rubrics | Enter or import a job description, edit a draft rubric, and approve a version |
| Resume ingestion | Upload PDF and DOCX resumes individually or in ZIP batches and track processing |
| Screening | Run the matcher and reviewer, inspect criterion scores, and read cited resume passages |
| Candidate directory | Review profiles, skills, experience, evidence coverage, and gaps |
| Shortlist and compare | Save recruiter decisions and compare compatible completed evaluations |
| Interview preparation | Generate technical and behavioral questions for shortlisted candidates |
| Email drafts | Prepare editable interview invitations and rejection drafts |
| Settings and MCP | Inspect integration configuration and use the recruitment and document extraction tool contracts |

## Capstone demo checks

- [Evaluation suite](docs/CAPSTONE_EVALUATION.md): parse 30 synthetic resumes, check an expected synthetic ranking, repeat fallback scoring five times, and compare a matched pair after blind processing. These are offline tests; real recruiter ranking and hosted-model validation are separate.
- [Interview handoff](docs/INTERVIEW_HANDOFF.md): run the approved question pack inside RecruitAI or download it for manual transfer.
- [Local MCP bridge](docs/MCP.md) and [optional observability](docs/OBSERVABILITY.md): set up tool access and metadata-only monitoring without exposing credentials.
- **Candidates → Search resume evidence** searches across the selected job or all jobs without changing scores. It defaults to keyword search. When the RAG dependencies, local models and Qdrant are ready, set ENABLE_SEMANTIC_POOL_SEARCH=true to add vector search and reranking. A failed semantic search falls back to keyword matching and is labeled as such.
- **Candidates → Portfolio review** lists explicitly labeled HTTPS portfolio links for manual review only. The app does not fetch the links, check GitHub, or use them to rank candidates.

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | React, Vite, React Router, TanStack Query, Recharts |
| API and authentication | FastAPI, Uvicorn, Pydantic, JWT |
| Data | SQLite for the local demo; PostgreSQL for production; async SQLAlchemy and Alembic |
| Extraction | Docling, RapidOCR, Python DOCX fallback |
| Retrieval | Sentence Transformers, Qdrant, cross-encoder reranking, lexical fallback |
| AI | Structured Groq or Gemini output with a matcher and reviewer workflow |
| Automated checks | GitHub Actions, pytest, Vitest, Ruff, mypy |

## System architecture

The React console calls the FastAPI REST API. The configured database stores jobs, rubric
versions, candidate profiles, screening runs, and decisions. Uploaded documents
are stored separately. The screening workflow takes extracted resume blocks,
prepares evidence for retrieval, and sends relevant passages to the configured
model provider. Results retain citations and evaluation status.

## Project workflow

1. **Create a job.** Enter the job description and define the criteria recruiters will use.
2. **Approve a rubric.** Review the weights and scoring anchors, then approve the rubric version.
3. **Upload resumes.** Follow batch processing and check extraction warnings before screening.
4. **Screen candidates.** Select the job and start a run. Blind screening masks identifying information before evidence retrieval and model calls.
5. **Review the evidence.** The matcher proposes criterion scores and citations. The reviewer checks supporting evidence, and Python calculates the weighted total.
6. **Record a decision.** Inspect the candidate profile, then shortlist, hold, or reject. Compare compatible shortlisted candidates and prepare interview questions or an editable email draft.

The total is `sum(criterion score × approved weight / 100)`, rounded to two decimal places.
A criterion without evidence earns zero and retains its weight in the total.
Verified evidence coverage is shown separately. Incomplete or provisional evaluations
are excluded from completed rankings. The recruiter makes the final decision and sends any messages.

## Project structure

```text
backend/
  recruitment_agent/   FastAPI routes, ingestion, agents, retrieval, scoring, and MCP
  migrations/          Alembic schema history
  tests/               Backend tests and synthetic upload cases
frontend/              React application, npm lockfile, and frontend tests
docs/                  Architecture, API, design, and evaluation documentation
pyproject.toml         Python dependency groups and tool configuration
requirements.txt      pip entry point for local setup
run-tests.ps1          Combined backend and frontend test runner
```

## Installation on Windows

Use Python 3.11–3.13, a Vite-compatible Node.js 22 installation, and PostgreSQL.
For vector retrieval, configure Qdrant. Configure a Groq or Gemini key for live model calls.

From the repository root:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix frontend ci
```

The requirements file installs the local package with its ingestion, retrieval,
MCP, and development extras. Dependency versions are managed in
[`pyproject.toml`](pyproject.toml).

### Configuration

| Setting | Purpose |
|---|---|
| `DATABASE_URL`, `APP_SECRET_KEY` | Database connection and private token-signing secret |
| `LLM_PROVIDER`, `GROQ_API_KEY`, `GEMINI_API_KEY` | Select the provider and set its API key |
| `QDRANT_URL`, `QDRANT_COLLECTION`, `QDRANT_API_KEY` | Configure vector retrieval |
| `UPLOAD_DIRECTORY`, `MAX_UPLOAD_BYTES` | Set resume storage and per-file size limit |
| `DOCUMENT_INTELLIGENCE_MCP_URL` | Optional document extraction service URL |
| `CORS_ORIGINS` | Allowed browser origins |
| `VITE_API_URL` | Public API base URL in `frontend/.env.local` |

Keep credentials in the private root `.env`. If the file already exists, keep
your current settings. For a new SQLite demo, create it with:

```dotenv
APP_ENV=development
APP_SECRET_KEY=replace-with-a-private-secret-at-least-32-characters
DATABASE_URL=sqlite+aiosqlite:///./recruitment_dev.db
CORS_ORIGINS=["http://localhost:5173"]
LLM_PROVIDER=gemini
GEMINI_MODEL=gemini-3.1-flash-lite
GEMINI_API_KEY=your-gemini-api-key
```

## Run the project

For a **new database only**, initialize SQLite from the repository root:

```powershell
@'
import asyncio
from recruitment_agent.app import app
from recruitment_agent.db import Base

async def initialize():
    async with app.state.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    await app.state.engine.dispose()

asyncio.run(initialize())
'@ | .\.venv\Scripts\python.exe -
```

For PostgreSQL instead, run `.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head`.
Then start FastAPI from the repository root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn recruitment_agent.app:app --app-dir backend --reload
```

In a second terminal, also from the root:

```powershell
npm.cmd --prefix frontend run dev
```

Open `http://localhost:5173`. Swagger UI is at `http://localhost:8000/docs`, and
the schema is at `http://localhost:8000/openapi.json`. See [API routes](docs/API.md)
and the [MCP guide](docs/MCP.md) for integration details.

## Mentor demonstration

Use synthetic resumes to show one complete screening run. Open an approved rubric,
expand an evaluation, and trace one criterion score back to its resume quotation.
Then save a shortlist decision and show where interview questions appear. If a run
is incomplete, show its status and explain the difference between failed processing
and missing resume evidence.

## Testing and evaluation

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run-tests.ps1
```

| Check | Recorded result on November 30, 2026 |
|---|---|
| Backend suite | 104 passed with 74.02% coverage |
| Synthetic upload evaluation | 25 passed, included in the backend count |
| Frontend suite | 4 passed across 3 test files |

See the [test cases](docs/TEST_CASES.md) and [evaluation report](docs/EVALUATION_REPORT.md)
for the expected outputs and actual results.

## Limitations

- Automated provider checks use test doubles. Live scoring accuracy and production retrieval quality remain unverified.
- Live external MCP behavior remains unverified.
- Screening uses in-process background work. Production deployments that require durable retries need a persistent job queue.

## Technical documentation

- [Product context](docs/PRODUCT.md) and [design system](docs/DESIGN.md)
- [Architecture](docs/ARCHITECTURE.md) and [agent workflow](docs/AGENT_WORKFLOW.md)
- [Low-level design](docs/LLD.md) and [project audit](docs/PROJECT_AUDIT.md)
