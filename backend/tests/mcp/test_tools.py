import uuid
from types import SimpleNamespace
from typing import Any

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
