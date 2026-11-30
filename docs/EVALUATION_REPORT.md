# Recruitment Screening Agent evaluation

Run on November 30, 2026, on Windows with Python 3.13.2 and the existing frontend dependencies.
From the repository root, run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run-tests.ps1
```

The script requires the local Python virtual environment with the `dev,mcp` extras
and installed frontend npm dependencies. It runs both suites and exits unsuccessfully if either fails.

| Check | Observed result |
|---|---|
| Backend pytest | 104 passed in 30.17 seconds, 74.02% coverage against the 70% gate |
| Synthetic upload evaluation | 25 of 25 passed, included in the backend count |
| MCP | Three recruitment tools exercised with an in-process fake service. The extraction server rejected two invalid requests, and a fake external peer verified the successful adapter response. |
| Frontend Vitest | 4 passed across 3 test files |
| Docker Compose configuration | Exit code 0. Docker reported a local config access warning. |

The first expanded run had 102 passes and two failures caused by an unsupported
keyword in the new MCP test client calls. The test calls were corrected and the
full single-command run then exited successfully.

## Missing or blocked

- The app has no GitHub webhook, diff parser, review-comment formatter, or PR processing workflow.
  Large PR and merge-conflict tests therefore have no implementation to exercise. Binary and
  oversized resume uploads are covered by the upload validator evaluation.
- A separate repository with 20 known code bugs was not created. The checked-in synthetic
  fixture manifest contains 24 intentional invalid upload inputs with expected outcomes.
  Those inputs are test cases rather than confirmed defects.
- Docker Compose defines app deployment services. No dedicated execution sandbox was found,
  and the Docker daemon was unavailable locally. Runtime isolation remains unverified.
- Live AI scoring quality and live external MCP behavior were outside the executed tests.
