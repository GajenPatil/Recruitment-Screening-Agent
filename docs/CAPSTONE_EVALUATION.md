# RecruitAI capstone evaluation

Run from the project root using the existing development and ingestion dependencies:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/evaluation -q -s --no-cov
```

| Check | Evidence and boundary |
| --- | --- |
| Upload guardrails | The existing 25 synthetic upload contract cases exercise file-type validation and error codes. |
| 30-resume parsing | 15 text-layer PDFs and 15 DOCX documents are generated, validated, and read using the actual offline extractor. Each has unique fixture text, one of three job families, and format-specific provenance checks. For PDF coverage, install the ingestion extra. |
| Ranking agreement | The existing lexical scoring fallback scores five synthetic profiles and compares its order to a fixture-authored reference with Spearman rank correlation. This is **not** a human recruiter benchmark. |
| Five-run consistency | The same resume and approved rubric are scored from scratch five times by the existing offline fallback. The test compares the total, individual criterion scores, and cited text on every pass. |
| Synthetic blind-screening pair | Two explicitly labeled fictional profiles have identical job evidence and different identity fields. The real blind preprocessing removes those fields before offline scoring; their totals and cited text must match. This is only a controlled fixture, not a demographic fairness claim. |

Observed on the development checkout: 30/30 documents parsed; synthetic Spearman rho 1.000; five fallback scores of 100.00 (spread 0.00); the matched blind-screening pair had a 0.00 score gap.

These tests do not contact a model provider, check GitHub, read real resumes, or modify the development database. They do not validate Docling OCR, hosted-model ranking or consistency, or fairness in production. The fallback scores remain marked incomplete by the app; this benchmark does not promote them to verified results. A real human-ranking evaluation requires a recruiter-provided ordering.