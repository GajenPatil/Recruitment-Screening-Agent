import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from mcp import Client
from recruitment_agent.mcp.document_intelligence import DocumentIntelligenceAdapter
from recruitment_agent.mcp.server import create_mcp_server


class FakeRecruitmentService:
    async def parse_resume(self, document_id: uuid.UUID, blind_mode: bool) -> dict[str, Any]:
        return {"document_id": str(document_id), "blind_mode": blind_mode, "status": "parsed"}

    async def score_candidate(
        self, candidate_id: uuid.UUID, job_id: uuid.UUID, rubric_id: uuid.UUID, blind_mode: bool
    ) -> dict[str, Any]:
        return {"candidate_id": str(candidate_id), "status": "scored", "evidence": []}

    async def generate_interview_questions(
        self, candidate_id: uuid.UUID, job_id: uuid.UUID, count: int
    ) -> dict[str, Any]:
        return {"candidate_id": str(candidate_id), "questions": [], "requested_count": count}


async def test_three_tools_are_listed_and_callable() -> None:
    server = create_mcp_server(FakeRecruitmentService())
    async with Client(server) as client:
        tools = await client.list_tools()
        assert {tool.name for tool in tools.tools} == {
            "parse_resume",
            "score_candidate",
            "generate_interview_questions",
        }
        document_id = uuid.uuid4()
        result = await client.call_tool(
            "parse_resume",
            {"input": {"document_id": str(document_id), "blind_mode": True}},
        )
        assert result.structured_content["document_id"] == str(document_id)
        assert result.structured_content["blind_mode"] is True
        identifiers = {
            "candidate_id": str(uuid.uuid4()),
            "job_id": str(uuid.uuid4()),
        }
        scored = await client.call_tool(
            "score_candidate", {"input": {**identifiers, "rubric_id": str(uuid.uuid4())}}
        )
        assert scored.structured_content == {
            "candidate_id": identifiers["candidate_id"],
            "status": "scored",
            "evidence": [],
        }
        questions = await client.call_tool(
            "generate_interview_questions", {"input": {**identifiers, "count": 7}}
        )
        assert questions.structured_content["requested_count"] == 7
        assert questions.structured_content["candidate_id"] == identifiers["candidate_id"]


@pytest.mark.parametrize(
    "document_id,schema", [("invalid", "resume"), (str(uuid.UUID(int=1)), "other")]
)
async def test_document_intelligence_tool_rejects_invalid_arguments(
    document_id: str, schema: str
) -> None:
    from recruitment_agent.mcp.document_intelligence_server import mcp

    async with Client(mcp) as client:
        assert {tool.name for tool in (await client.list_tools()).tools} == {"extract_fields"}
        result = await client.call_tool(
            "extract_fields",
            {"document_id": document_id, "schema_name": schema},
        )
        assert result.is_error


class FakeExternalClient:
    def __init__(self, _: str) -> None:
        pass

    async def __aenter__(self) -> "FakeExternalClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        pass

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        assert name == "extract_fields"
        assert arguments["schema_name"] == "resume"
        return SimpleNamespace(structured_content={"name": "Test Candidate", "skills": ["Python"]})


async def test_document_intelligence_contract_adapter() -> None:
    adapter = DocumentIntelligenceAdapter(
        "https://document-intelligence.test/mcp", client_factory=FakeExternalClient
    )
    result = await adapter.extract_fields(document_id="doc-1")
    assert result["skills"] == ["Python"]
