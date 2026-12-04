import uuid

import httpx
import pytest
from mcp import Client
from recruitment_agent.mcp.local_bridge import LocalRecruitmentBridge, local_api_base
from recruitment_agent.mcp.server import create_mcp_server

JOB, CANDIDATE, DOCUMENT, RUBRIC, RUN = (str(uuid.UUID(int=i)) for i in range(1, 6))


async def test_local_tools_delegate_with_authentication_and_keep_blind_profile_private() -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.url.host == "127.0.0.1"
        assert request.headers["Authorization"] == "Bearer demo-test-token"
        match request.url.path:
            case "/api/v1/candidates":
                assert request.url.params["document_id"] == DOCUMENT
                return httpx.Response(
                    200,
                    json=[
                        {
                            "document_id": DOCUMENT,
                            "id": CANDIDATE,
                            "job_id": JOB,
                            "document_status": "extracted",
                            "requires_human_review": False,
                            "profile": {"name": "Private Example"},
                        }
                    ],
                )
            case "/api/v1/screening-runs":
                if request.method == "POST":
                    assert CANDIDATE in request.content.decode()
                    return httpx.Response(202, json={"id": RUN})
                return httpx.Response(200, json=[{"id": RUN, "status": "completed"}])
            case p if p == f"/api/v1/screening-runs/{RUN}/results":
                return httpx.Response(
                    200,
                    json=[{"candidate_id": CANDIDATE, "criterion_scores": [{"quote": "Python"}]}],
                )
            case p if p == f"/api/v1/jobs/{JOB}/candidates/{CANDIDATE}/interview-questions":
                assert request.method == "POST"
                return httpx.Response(201, json={"id": RUN, "questions": ["One?", "Two?"]})
        raise AssertionError("unexpected endpoint")

    bridge = LocalRecruitmentBridge(
        "http://localhost:8000/api/v1", "demo-test-token", transport=httpx.MockTransport(handler)
    )
    async with Client(create_mcp_server(bridge)) as client:
        parsed = await client.call_tool(
            "parse_resume", {"input": {"document_id": DOCUMENT, "blind_mode": True}}
        )
        assert not parsed.is_error
        assert parsed.structured_content["profile"] == {}
        assert parsed.structured_content["candidate_id"] == CANDIDATE
        scored = await client.call_tool(
            "score_candidate",
            {"input": {"candidate_id": CANDIDATE, "job_id": JOB, "rubric_id": RUBRIC}},
        )
        assert not scored.is_error
        assert scored.structured_content["blind_mode"] is True
        assert scored.structured_content["result"]["criterion_scores"][0]["quote"] == "Python"
        questions = await client.call_tool(
            "generate_interview_questions",
            {"input": {"candidate_id": CANDIDATE, "job_id": JOB, "count": 1}},
        )
        assert not questions.is_error
        assert questions.structured_content["questions"] == ["One?"]
    assert len(requests) == 5


@pytest.mark.parametrize(
    "url",
    ["https://127.0.0.1/api/v1", "http://example.test/api/v1", "http://127.0.0.1/"],
)
def test_only_local_recruitai_api_is_allowed(url: str) -> None:
    with pytest.raises(ValueError, match="loopback"):
        local_api_base(url)


async def test_no_redirect_or_token_in_error() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(302, headers={"Location": "http://example.test"})

    bridge = LocalRecruitmentBridge(
        "http://127.0.0.1:8000/api/v1",
        "demo-test-token",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(RuntimeError, match="HTTP 302") as error:
        await bridge.parse_resume(uuid.UUID(DOCUMENT), False)
    assert "demo-test-token" not in str(error.value)
    assert len(calls) == 1
