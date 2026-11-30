# Test Case Register

| ID | Module | Case | Expected result | Status |
|---|---|---|---|---|
| FND-001 | Config | Synchronous DB driver | Rejected during settings validation | Automated |
| FND-002 | Config | Default secret in production | Startup rejected | Automated |
| FND-003 | Security | JWT round trip | Typed claims preserved | Automated |
| FND-004 | API | Health | 200 with service/version and request ID | Automated |
| FND-005 | API | Readiness with DB | 200 and dependency status | Automated |
| FND-006 | API | Invalid run operation | 422; operation is not accepted | Automated |
| ING-001 | Parsing | Blank resume | Explicit invalid/empty result; no fields invented | Passed |
| ING-002 | Parsing | Image-only PDF | OCR attempted; warning or typed failure | Planned |
| ING-003 | Security | Hidden prompt injection | Flagged and excluded from instruction context | Passed |
| ING-004 | API | Unauthenticated batch creation | Rejected with 401 | Passed |
| ING-005 | API | Two valid resumes | Stored, extracted and batch completed | Passed |
| ING-006 | API | Spoofed PDF upload | Rejected with typed MIME mismatch | Passed |
| RAG-001 | Retrieval | Deterministic criterion query | Expected evidence appears in top-k | Passed |
| RAG-002 | Retrieval | Candidate metadata filter | Only allowed candidate evidence returned | Passed |
| RAG-003 | Chunking | Long block with overlap | Page and block provenance preserved | Passed |
| RAG-004 | Evaluation | Known rankings | Recall@k and MRR calculated correctly | Passed |
| RAG-005 | Integration | Qdrant in-memory engine | Upsert/query returns typed cited hit | Passed |
| AGT-001 | Scoring | No supporting evidence | Missing-evidence status; no positive claim | Planned |
| AGT-002 | Consistency | Same input five times | Variance reported from actual runs | Planned |
| AGT-003 | Scoring | Unsupported citation | Locally rejected and matcher retried | Passed |
| AGT-004 | Rubric | Draft rubric screening | Rejected before agent execution | Passed |
| AGT-005 | Rubric | Invalid weights | API rejects weights not totaling 100 | Passed |
| AGT-006 | Review | Approved evidence-backed score | Deterministic weighted total returned | Passed |
| SCR-001 | Ranking | Mixed completed and unscored results | Only scored candidates ranked descending | Passed |
| SCR-002 | Ranking | Equal total scores | Stable candidate-ID tie-break applied | Passed |
| MCP-001 | MCP | Three own tools | Schema and behavior tests pass | Passed |
| MCP-002 | Integration | Fake extract_fields | Adapter contract passes | Passed |

## Synthetic upload evaluation

The executable [fixture manifest](../backend/tests/evaluation/fixtures/ingestion.json) lists
all 25 cases with input bytes, size limits, and exact expected outputs. These cases evaluate the
upload validator. They do not measure AI candidate scoring quality.

| Fixture IDs | Count | Expected output |
|---|---:|---|
| ING-B1 through ING-B7 | 7 | `unsupported_type` for unsupported filenames containing binary data |
| ING-B8 through ING-B14 | 7 | `mime_mismatch` for incorrect or truncated PDF signatures |
| ING-B15 through ING-B21 | 7 | `mime_mismatch` for malformed or non-DOCX input |
| ING-B22 | 1 | `missing_filename` |
| ING-B23 | 1 | `empty_file` |
| ING-B24 | 1 | `file_too_large` at one byte over the limit |
| ING-C25 | 1 | `pdf` for uppercase extension at the exact limit |

The MCP suite calls `parse_resume`, `score_candidate`, and
`generate_interview_questions` through an in-process client with a fake recruitment
service. It calls the actual `extract_fields` server with an invalid UUID and
an unsupported schema, expecting MCP errors in both cases. A fake external peer
also verifies the adapter's successful extraction contract.
