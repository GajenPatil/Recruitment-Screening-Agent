import asyncio
import os
import uuid
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel
from sqlalchemy import select

from recruitment_agent.config import get_settings
from recruitment_agent.db import create_engine, create_session_factory
from recruitment_agent.ingestion.extractor import DoclingExtractor
from recruitment_agent.ingestion.storage import LocalDocumentStorage
from recruitment_agent.models import Candidate, ResumeDocument

settings = get_settings()
server_settings = settings.model_copy(
    update={"database_url": settings.document_intelligence_database_url or settings.database_url}
)
engine = create_engine(server_settings)
session_factory = create_session_factory(engine)
storage = LocalDocumentStorage(Path(settings.upload_directory))
extractor = DoclingExtractor(timeout_seconds=settings.extraction_timeout_seconds)

mcp = MCPServer(
    "Document Intelligence",
    instructions=(
        "Look up stored recruitment documents and return structured, untrusted extracted content."
    ),
)


class ExtractFieldsResult(BaseModel):
    document_id: str
    schema_name: str
    filename: str
    status: str
    fields: dict[str, Any]
    markdown: str
    blocks: list[dict[str, Any]]
    warnings: list[str]
    injection_findings: list[dict[str, Any]]


@mcp.tool()
async def extract_fields(document_id: str, schema_name: str = "resume") -> ExtractFieldsResult:
    """Return extracted text and structured fields for a stored document UUID."""
    try:
        parsed_id = uuid.UUID(document_id)
    except ValueError as error:
        raise ValueError("document_id must be a valid UUID") from error
    if schema_name not in {"resume", "job_description"}:
        raise ValueError("schema_name must be resume or job_description")

    async with session_factory() as session:
        document = await session.get(ResumeDocument, parsed_id)
        if document is None:
            raise ValueError("Document not found")
        candidate = await session.scalar(
            select(Candidate).where(Candidate.document_id == document.id)
        )
        extraction = document.extraction_json
        markdown = document.extracted_markdown

    if extraction is None or not markdown:
        source = storage.resolve(document.storage_key)
        result = await asyncio.to_thread(extractor.extract, source)
        extraction = result.model_dump(mode="json")
        markdown = result.markdown

    return ExtractFieldsResult(
        document_id=str(document.id),
        schema_name=schema_name,
        filename=document.original_filename,
        status=document.status.value,
        fields=candidate.profile_json if candidate is not None else {},
        markdown=markdown,
        blocks=extraction.get("blocks", []),
        warnings=extraction.get("warnings", []),
        injection_findings=extraction.get("injection_findings", []),
    )


def main() -> None:
    host = os.getenv("DOCUMENT_INTELLIGENCE_MCP_HOST", "127.0.0.1")
    port = int(os.getenv("DOCUMENT_INTELLIGENCE_MCP_PORT", "9000"))
    mcp.run(
        transport="streamable-http",
        host=host,
        port=port,
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
    )


if __name__ == "__main__":
    main()
