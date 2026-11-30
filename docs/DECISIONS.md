# Architecture Decisions

## ADR-001: React frontend instead of Streamlit

Accepted. React/TypeScript provides a maintainable responsive dashboard while preserving the
capstone rule that the frontend calls only REST endpoints.

## ADR-002: Cloud LLM provider gateway

Accepted. Groq is primary, with a Gemini adapter. Ollama and locally hosted
generative models are excluded. Prompts and model selection remain configuration.

## ADR-003: PostgreSQL plus Qdrant

Accepted. PostgreSQL owns transactional and audit data; Qdrant owns embedding search. Vector
records contain relational IDs rather than becoming the system of record.

## ADR-004: Human-owned disposition

Accepted. AI produces evidence, scores and drafts; only an authenticated human can persist a
hiring disposition.
