# Project audit

Audit date: 2026-11-30
Scope: application source, configuration, tests, Docker definitions, dependencies, AI workflow,
RAG, authentication, persistence, and recruiter-facing UI. The existing file structure was
preserved as requested.

## Executive assessment

RecruitAI is a working evidence-grounded recruitment application, not a basic chatbot. Its core
workflow is appropriate for the business problem: resumes are validated and extracted, candidate
evidence is retrieved per approved rubric criterion, a matcher proposes cited scores, a reviewer
validates the result, deterministic code calculates totals, and the recruiter owns disposition.

The project already has strong foundations: typed FastAPI boundaries, Pydantic structured outputs,
SQLAlchemy persistence, prompt-injection detection, blind-mode preprocessing, bounded agent calls,
Qdrant-compatible RAG, role checks, React route lazy loading, light/dark themes, Docker definitions,
and meaningful automated coverage.

It is suitable for demonstration and controlled evaluation. It is not yet ready for an
unattended multi-instance production deployment because background execution is process-local,
refresh tokens are browser-stored, provider quality has not been evaluated against a labeled
recruitment dataset, and live cloud/MCP integrations were not available during this audit.

## Verified baseline

| Check | Result |
|---|---|
| Backend tests | 74 passed |
| Backend coverage | 72.5%, above the configured 70% gate |
| Ruff | Passed |
| Strict MyPy | Passed across 44 source files |
| Frontend tests | 3 passed |
| Frontend ESLint | Passed |
| Frontend production build | Passed |
| Python dependency consistency | `pip check` passed |
| npm production vulnerability audit | Passed; 0 known vulnerabilities across 45 production dependencies |
| Python vulnerability audit | Not completed; `pip-audit` is not installed |

## Findings and remediation

### Critical integrity

- **Resolved:** `POST /api/v1/run` previously returned an accepted status and random run ID without
  executing or persisting work. It now returns `501 Not Implemented` and directs clients to the
  real typed workflows. The product no longer simulates agent execution.
- **Resolved:** manual screening could queue a candidate already being processed. Active candidate
  runs are now rejected with `409 Conflict`.
- **Open:** extraction and screening use FastAPI in-process background work. A server restart can
  strand processing records. Production requires a durable queue with lease, retry, heartbeat,
  dead-letter, and recovery semantics.

### AI and agent workflow

- **Resolved:** matcher instructions now use explicit professional score bands, require evidence,
  prohibit protected-attribute inference, and demand evidence/gap rationales.
- **Resolved:** the reviewer validates citations and scoring consistency; weighted totals remain
  deterministic application code.
- **Resolved:** interview generation treats resume evidence as untrusted and guarantees five HR
  plus five technical questions through validated provider output and a deterministic fallback.
- **Resolved:** rubric suggestions and recruitment email drafts now use validated LLM outputs.
  Suggested rubrics remain unsaved drafts, and email drafts are never sent automatically.
- **Resolved:** transient provider timeouts, network failures, rate limits, and 5xx responses use
  bounded retries. Authentication, rejected requests, and invalid output fail immediately.
- **Resolved:** provider logging records attempt count, duration, and available token usage without
  prompts, resume content, credentials, or raw responses.
- **Open:** token and latency telemetry is logged but not persisted per screening run. Production
  cost analysis needs a dedicated execution-event table and retention policy.
- **Open:** AI quality needs a labeled benchmark for ranking agreement, citation faithfulness,
  retrieval recall, question usefulness, and score consistency.
- **Decision:** no open-ended planner, long-term conversational memory, or extra agent was added.
  Recruitment screening is a fixed, consequential workflow; explicit state transitions and
  allowlisted operations are safer and easier to evaluate than autonomous tool selection.

### RAG and document safety

- **Present:** PDF/DOCX signature checks, bounded ZIP expansion, file-count/size limits, Docling
  extraction, prompt-injection findings, blind identity preprocessing, stable chunks, embeddings,
  candidate filters, reranking, citation validation, and lexical degraded mode.
- **Open:** vector deletion/retention is not coordinated with every relational deletion path.
- **Open:** no labeled retrieval corpus is committed, so model quality claims would be premature.
- **Open:** the lexical fallback is transparent and deterministic but is not semantically equivalent
  to the configured embedding/reranking pipeline.

### Security

- **Resolved:** production startup rejects the default secret, missing provider credential, public
  registration, wildcard CORS, and SQLite.
- **Present:** passwords use salted scrypt, JWTs have type/expiry/JTI claims, APIs use role checks,
  SQL is parameterized, secrets stay backend-only, and logs avoid document bodies.
- **Open:** access and refresh tokens are stored in `localStorage`, which increases XSS impact.
  Production should move refresh tokens to rotated Secure, HttpOnly, SameSite cookies and add
  revocation/reuse detection.
- **Open:** authentication and costly endpoints need a shared rate limiter at the reverse proxy or
  Redis layer. An in-process limiter would provide misleading protection in multiple instances.
- **Open:** resource ownership is role-based rather than tenant-scoped. Multi-tenant deployment
  requires organization membership and per-resource authorization.

### Backend and data

- **Present:** request validation, timeouts, correlation IDs, safe 500 responses, partial batch
  outcomes, unique constraints, and explicit statuses.
- **Open:** `api/screening.py` contains orchestration and HTTP mapping in one large module. It works
  and is tested, but future maintenance should extract use-case services only when that can be done
  without disrupting the requested structure.
- **Open:** HTTP errors are not yet uniformly wrapped in the documented error envelope; the frontend
  accepts both FastAPI `detail` and structured `error.message` formats.
- **Open:** audit-event storage exists but important mutations do not consistently emit events.

### Frontend and UX

- **Resolved:** route-level lazy loading, query caching, responsive navigation, persistent themes,
  accessible focus, real loading/error/empty states, and a professional evidence-disclosure pattern
  are present.
- **Resolved:** an application error boundary provides a recoverable full-screen failure state.
- **Resolved:** API calls have a bounded client timeout, clearer offline/timeout messages, and a
  single-flight refresh request to prevent concurrent token-refresh races.
- **Open:** refresh-token storage remains the primary frontend security limitation.
- **Open:** the largest chart chunk should be evaluated for further lazy loading if field telemetry
  shows slow analytics-page interaction on target devices.

## Improvement roadmap

### Before production

1. Replace in-process background tasks with a durable worker and recovery scheduler.
2. Implement cookie-based refresh rotation, revocation, CSRF protection, and shared rate limiting.
3. Add tenant/resource ownership checks and comprehensive mutation audit events.
4. Persist execution telemetry and establish privacy-aware retention.
5. Run provider, Qdrant, MCP, OCR, and Docker smoke tests in the deployment environment.
6. Run dependency vulnerability scans in CI with registry access.
7. Create and execute the labeled AI/RAG evaluation suite.

### Subsequent hardening

1. Standardize all API errors without breaking clients.
2. Extract screening orchestration into tested use-case services when structural change is allowed.
3. Add queue cancellation, safe retry, and stalled-task recovery controls.
4. Add browser end-to-end tests for recruiter workflows and responsive/theme variants.

## Production readiness decision

**Status: conditional / not yet approved for unattended production.** The application is coherent,
tested, and suitable for demos and supervised pilots. The durable worker, authentication-token
hardening, tenant authorization, live integration verification, and measured AI evaluation remain
release blockers.
