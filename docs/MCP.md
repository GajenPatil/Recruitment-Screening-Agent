# MCP Contract

The service exposes `parse_resume`, `score_candidate`, and
`generate_interview_questions`. Each returns structured content plus trace/run metadata and
typed warnings. The server never returns secrets or unrestricted filesystem references.

The implementation targets the official MCP Python SDK v2 and supports the SDK's in-process
transport for tests. Production deployment uses Streamable HTTP or stdio rather than legacy SSE.

The Document Intelligence integration consumes `extract_fields` through an adapter. CI uses a
contract-compliant fake. Live status remains **not verified** until the external team's server
is available and passes the same contract and integration tests.
