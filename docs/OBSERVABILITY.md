# Optional Langfuse monitoring

RecruitAI runs without Langfuse. When opted in, it records one metadata-only span per structured Groq or Gemini call, including response validation. The span includes the provider, configured model identifier, known operation name, elapsed milliseconds, and outcome. It never includes prompts, resume text, job text, responses, account identifiers, or exception messages. An unavailable SDK does not interrupt screening.

Only enable this for an authorized Langfuse workspace. Use the backend virtual environment to install the [compatible Python SDK](https://langfuse.com/docs/observability/sdk/overview), for example:

```powershell
.\.venv\Scripts\python.exe -m pip install "langfuse>=5,<6"
```

Set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and (if needed) `LANGFUSE_BASE_URL` in the environment of the backend process. Then set `RECRUITAI_LANGFUSE_ENABLED=true` in that environment and restart the backend. Do not put credentials in tracked files. Unset the opt-in flag and restart to disable exports. Do not add auto-instrumentation that records prompts or model responses.

The [manual span API](https://langfuse.com/docs/observability/sdk/instrumentation) is tested using an injected fake SDK. No live workspace or credentials are needed for the tests.
