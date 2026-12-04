"""A stdio-only bridge to the authenticated RecruitAI API on this computer."""

import asyncio
import os
import uuid
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from recruitment_agent.mcp.server import create_mcp_server


def local_api_base(value: str) -> str:
    try:
        parts = urlsplit(value)
        host = parts.hostname
        port = parts.port or 80
    except ValueError:
        raise ValueError("RecruitAI MCP requires a valid local API URL") from None
    if (
        parts.scheme != "http"
        or host not in {"127.0.0.1", "::1", "localhost"}
        or parts.username is not None
        or parts.password is not None
        or parts.path.rstrip("/") != "/api/v1"
        or parts.query
        or parts.fragment
    ):
        raise ValueError("RecruitAI MCP accepts only a loopback HTTP URL ending in /api/v1")
    address = "[::1]" if host == "::1" else "127.0.0.1"
    return f"http://{address}:{port}/api/v1/"


class LocalRecruitmentBridge:
    def __init__(
        self,
        base_url: str,
        access_token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        attempts: int = 10,
        interval_seconds: float = 1,
    ) -> None:
        self.base_url = local_api_base(base_url)
        if not access_token or any(char.isspace() for char in access_token):
            raise ValueError("Set RECRUITAI_MCP_ACCESS_TOKEN to a local RecruitAI access token")
        self._token = access_token
        self._transport = transport
        self._attempts = attempts
        self._interval = interval_seconds

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                headers={"Authorization": f"Bearer {self._token}"},
                follow_redirects=False,
                trust_env=False,
                timeout=10,
                transport=self._transport,
            ) as client:
                response = await client.request(method, path, **kwargs)
        except httpx.RequestError:
            raise RuntimeError("The local RecruitAI API could not be reached") from None
        if response.status_code == 401:
            raise RuntimeError("The RecruitAI access token is missing, invalid, or expired")
        if not response.is_success:
            raise RuntimeError(f"The local RecruitAI API returned HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise RuntimeError("The local RecruitAI API returned invalid JSON") from None

    async def parse_resume(self, document_id: uuid.UUID, blind_mode: bool) -> dict[str, Any]:
        records = await self._request("GET", "candidates", params={"document_id": str(document_id)})
        matched = next((r for r in records if r["document_id"] == str(document_id)), None)
        if matched is None:
            raise RuntimeError("Process this document in RecruitAI before requesting its profile")
        return {
            "document_id": str(document_id),
            "candidate_id": matched["id"],
            "job_id": matched["job_id"],
            "status": matched["document_status"],
            "requires_human_review": matched["requires_human_review"],
            "blind_mode": blind_mode,
            "profile": {} if blind_mode else matched["profile"],
        }

    async def score_candidate(
        self, candidate_id: uuid.UUID, job_id: uuid.UUID, rubric_id: uuid.UUID, blind_mode: bool
    ) -> dict[str, Any]:
        """Queue one authorized screening and briefly poll for its evidence-bearing result."""
        run = await self._request(
            "POST",
            "screening-runs",
            json={
                "candidate_ids": [str(candidate_id)],
                "job_id": str(job_id),
                "rubric_id": str(rubric_id),
            },
        )
        run_id = str(uuid.UUID(run["id"]))
        for attempt in range(self._attempts):
            runs = await self._request("GET", "screening-runs", params={"job_id": str(job_id)})
            current = next((r for r in runs if r["id"] == run_id), None)
            if current and current["status"] in {"completed", "partial", "failed"}:
                results = await self._request("GET", f"screening-runs/{run_id}/results")
                item = next((r for r in results if r["candidate_id"] == str(candidate_id)), None)
                return {
                    "run_id": run_id,
                    "status": current["status"],
                    "blind_mode": True,
                    "result": item,
                }
            if attempt + 1 < self._attempts:
                await asyncio.sleep(self._interval)
        return {
            "run_id": run_id,
            "status": "pending",
            "blind_mode": True,
            "message": "RecruitAI is still screening. Open Screening results for this run.",
        }

    async def generate_interview_questions(
        self, candidate_id: uuid.UUID, job_id: uuid.UUID, count: int
    ) -> dict[str, Any]:
        if count > 10:
            raise ValueError("This app creates a question pack of up to 10 questions")
        pack = cast(
            dict[str, Any],
            await self._request(
                "POST", f"jobs/{job_id}/candidates/{candidate_id}/interview-questions"
            ),
        )
        return {**pack, "questions": pack["questions"][:count]}


def main() -> None:
    bridge = LocalRecruitmentBridge(
        os.getenv("RECRUITAI_MCP_API_URL", "http://127.0.0.1:8000/api/v1"),
        os.getenv("RECRUITAI_MCP_ACCESS_TOKEN", ""),
    )
    create_mcp_server(bridge).run(transport="stdio")


if __name__ == "__main__":
    main()
