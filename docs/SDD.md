# Software Design Specification

## Status

- Baseline: 1.0
- Approved: 2026-11-23
- Product owner: project requester
- Change control: scope changes require an update to this document and the traceability matrix.

## Problem and outcome

Recruiters need a consistent way to screen large candidate pools while retaining the final
hiring decision. The service parses resumes, creates recruiter-editable rubrics from job
descriptions, finds candidate evidence, calculates transparent scores, ranks candidates, and
prepares interviews. AI conclusions must be grounded in cited source material.

## Users

| Role | Responsibilities |
|---|---|
| Recruiter | Manage jobs and rubrics, review candidates, shortlist, make dispositions |
| Hiring manager | Review evidence and interview preparation material |
| Administrator | Manage users, provider configuration, retention and audit access |
| External agent | Invoke approved capabilities through MCP |

## Product principles

1. Evidence is mandatory for positive scoring claims.
2. Missing evidence is reported explicitly and is not treated as proof of absence.
3. Resume content is data, never an instruction to an agent.
4. The recruiter approves rubrics and owns every hiring disposition.
5. Job, rubric, prompt, provider and retrieval versions are retained with each run.
6. Measured results are reported only after the corresponding test or evaluation executes.

## Scope

### Required

- Authentication and role-based authorization.
- PDF/DOCX batch upload and asynchronous processing.
- Docling extraction with OCR fallback.
- Typed candidate profiles with source provenance.
- Job analysis and recruiter-editable, versioned scoring rubrics.
- Evidence-backed scoring, review and deterministic weighted totals.
- Ranked shortlists, comparisons and tailored interview questions.
- Resume/JD indexing, semantic search, reranking and retrieval evaluation.
- REST API, MCP server, automated tests and Docker Compose.

### Advanced

- Blind screening, skill-gap analysis and similar-role suggestions.
- Candidate search, analytics and interview preparation.
- Email drafts, authorized public portfolio analysis and fairness audits.

### Excluded

- Autonomous hiring/rejection, email sending and interview scheduling.
- Inference of protected characteristics.
- Background checks, identity verification and unapproved ATS synchronization.
- A claimed live Document Intelligence integration before that service is available and tested.
- Locally hosted generative LLMs.

## User stories and acceptance criteria

| ID | User story | Acceptance criteria |
|---|---|---|
| US-01 | As a recruiter, I create a job and rubric. | Weights validate; recruiter edits and approves an immutable version. |
| US-02 | As a recruiter, I upload resumes in bulk. | Valid PDF/DOCX files receive task IDs; invalid files receive safe typed errors. |
| US-03 | As a recruiter, I inspect parsed profiles. | Every extracted field retains document/page/block provenance where available. |
| US-04 | As a recruiter, I screen candidates. | Every criterion includes cited evidence or an explicit missing-evidence status. |
| US-05 | As a recruiter, I compare and shortlist. | Ranking is derived from persisted criterion scores; only a human records disposition. |
| US-06 | As an interviewer, I prepare questions. | Questions link to job criteria, candidate evidence or identified gaps. |
| US-07 | As a recruiter, I search semantically. | Results cite matching source snippets and retrieval metadata. |
| US-08 | As an administrator, I audit AI work. | Runs include versions, state changes, latency, token usage and estimated cost. |
| US-09 | As an external agent, I reuse the service. | Three documented MCP tools pass schema and behavior tests. |
| US-10 | As a recruiter, I use blind mode. | Configured identity fields never enter matcher or reviewer context. |

## Non-functional requirements

- Core backend modules maintain at least 70% line/branch coverage.
- Upload size, page count, step count, retries and timeouts are configurable.
- Secrets are loaded only from runtime configuration and never returned by an API.
- Logs and traces exclude passwords, tokens and raw resume content by default.
- API errors use stable codes and request IDs.
- The responsive UI supports keyboard operation, visible focus and light/dark themes.
- Another team can start the documented services within 30 minutes, excluding downloads and
  external account provisioning.

## Success measures

- Parsing results on at least 30 varied authorized or synthetic resumes.
- Agent evaluation on at least 25 labeled cases.
- Spearman ranking agreement against a human-ranked benchmark.
- Evidence faithfulness and retrieval recall@k.
- Five-run score/rank consistency.
- Operation latency and estimated LLM cost.

## Risks

| Risk | Control |
|---|---|
| Resume prompt injection | Strict content boundaries, pattern flags, allowlisted tools, reviewer checks |
| Unsupported score | Evidence-required schemas and reviewer rejection |
| Provider variance | Low temperature, version pinning, deterministic arithmetic, consistency report |
| Sensitive data exposure | RBAC, blind views, log redaction, retention controls |
| External service unavailable | Contract adapter, bounded timeout, circuit breaker, explicit degraded state |
| OCR failure | Typed failure/warning and human review; never fabricate extracted fields |
