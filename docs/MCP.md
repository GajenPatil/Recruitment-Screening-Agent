# RecruitAI MCP bridge

RecruitAI exposes three recruiter tools over MCP using **local stdio**:

| Tool | Behavior |
| --- | --- |
| parse_resume | Looks up the processed profile for an uploaded document ID. Process the upload in RecruitAI first. Blind mode returns processing metadata only, not potentially identifying profile text. |
| score_candidate | Queues a single candidate against an approved rubric. Returns the cited result if it finishes during a short poll; otherwise returns a pending run ID. The backend always screens in blind mode. |
| generate_interview_questions | Creates the standard question pack for an eligible, shortlisted candidate. The tool returns up to 10 questions, capped by the requested count. |

The bridge uses the same authentication and recruiter checks as FastAPI. It cannot shortlist,
send email, or bypass the usual approval requirements. It accepts only a local loopback API URL
and never follows redirects or sends data to a configurable remote host.

## Run locally (Windows PowerShell)

1. Start the RecruitAI FastAPI backend as described in the main README.
2. If the MCP extra is not installed, run **python -m pip install -e ".[mcp]"** in the project virtual environment.
3. Sign in to RecruitAI and obtain an **access token** from the local API. Use **POST /api/v1/auth/login** in the local API docs at **http://127.0.0.1:8000/docs**. Do not use a refresh token.
4. Set the token and run the bridge in the same shell. PowerShell 7:

~~~powershell
$env:RECRUITAI_MCP_ACCESS_TOKEN = Read-Host -MaskInput "Paste the local access token"
$env:PYTHONPATH = "backend"
.\.venv\Scripts\python.exe -m recruitment_agent.mcp.local_bridge
~~~

For a desktop MCP client, use that Python executable and module command as its local stdio
server, with the project's directory as its working directory and the two environment variables
above. Configure the token via your client's private secret controls, not in shared files or chat.
The standard access token expires; renew it through RecruitAI when needed. If the port differs,
set **RECRUITAI_MCP_API_URL** to **http://127.0.0.1:PORT/api/v1**.

## Verification and external Document Intelligence

The tests call all three tools through the installed MCP Python SDK and an isolated mocked
HTTP transport. They verify the bridge contract, not a production connection.

The Document Intelligence integration consumes **extract_fields** through its existing adapter.
Its contract is tested in-process; connection to an external team's live server requires that
server's authorized URL and has not been verified.
