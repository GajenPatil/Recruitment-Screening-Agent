# Agent workflow

## Why this is a constrained agent

Recruitment scoring is consequential and has a known task graph. RecruitAI therefore uses a
bounded, typed workflow rather than an open-ended conversational planner. Tool choices are
allowlisted by the API operation, state is persisted, retries are bounded, and a model cannot make
the final hiring disposition.

## Screening flow

```mermaid
flowchart TD
    A[Recruiter uploads resumes] --> B[Validate type, signature, size and archive limits]
    B --> C[Extract text and provenance]
    C --> D[Detect prompt-injection patterns]
    D --> E[Create candidate and blind resume chunks]
    E --> F[Load latest approved rubric]
    F --> G[Retrieve and rerank evidence per criterion]
    G --> H[Matcher proposes cited criterion scores]
    H --> I[Validate criterion set and citations locally]
    I -->|Invalid and retries remain| H
    I --> J[Reviewer checks evidence and rating consistency]
    J -->|Rejected and retries remain| H
    J --> K[Calculate weighted total in deterministic code]
    K --> L[Persist result, findings and retrieval mode]
    L --> M[Recruiter shortlists, holds or rejects]
```

## State and context

- A screening run persists `created`, `processing`, `completed`, `partial`, or `failed`.
- Each candidate persists its own pending/processing/result state and cited criterion output.
- Context contains only the approved rubric and bounded retrieved evidence for that candidate.
- Blind preprocessing removes name, contact details, gender cues, photo references and education
  institution identity before matcher/reviewer context.
- Conversation memory is intentionally absent: prior recruiter chat must not influence a score.
- Long-term history is the persisted rubric, run, score, evidence, finding and disposition record.

## Recovery behavior

- Invalid citations or missing criteria trigger a bounded matcher correction loop.
- Provider timeouts, network failures, rate limits and server failures receive up to three
  transport attempts with exponential backoff.
- Non-retryable authentication, rejected request and invalid structured output errors stop early.
- When the provider is unavailable, development/test deployments use explicit deterministic
  evidence matching and record that mode; no model answer is fabricated.
- Partial candidate failures do not discard successful results.

## Interview preparation

Only shortlisted candidates are eligible. The generator receives the approved rubric, latest
screening outcome and retrieved candidate evidence. It returns structured technical and behavioral
questions. The API deduplicates and completes the pack to exactly five questions in each category.
Questions probe evidence and gaps without exposing internal source identifiers or chain-of-thought.

## Human control

Rubrics can be edited as drafts and become immutable when approved. AI scores rank evidence; they
do not set dispositions. Shortlist, hold and rejection remain authenticated recruiter actions.
Destructive resource deletion is explicit and blocked while processing is active.

## Evaluation contract

Production evaluation should report citation faithfulness, retrieval recall@k/MRR, score error
against a labeled rubric, rank correlation with independent reviewers, question usefulness,
five-run consistency, latency, token usage and failure recovery. No quality claim should be made
until the corresponding benchmark has executed.
