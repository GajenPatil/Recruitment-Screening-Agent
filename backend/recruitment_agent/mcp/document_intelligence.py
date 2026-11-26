from typing import Any, Protocol


class MCPClient(Protocol):
    async def __aenter__(self) -> "MCPClient": ...

    async def __aexit__(self, *args: object) -> None: ...

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any: ...


class DocumentIntelligenceAdapter:
    """Client for the other team's extract_fields tool; live status is not assumed."""

    def __init__(self, url: str, client_factory: Any | None = None) -> None:
        self.url = url
        self.client_factory = client_factory

    def _client(self) -> Any:
        if self.client_factory is not None:
            return self.client_factory(self.url)
        try:
            from mcp import Client
        except ImportError as error:
            raise RuntimeError("Install the project with the mcp extra") from error
        return Client(self.url)

    async def extract_fields(
        self, *, document_id: str, schema_name: str = "resume"
    ) -> dict[str, Any]:
        async with self._client() as client:
            result = await client.call_tool(
                "extract_fields",
                {"document_id": document_id, "schema_name": schema_name},
            )
        structured = getattr(result, "structured_content", None)
        if not isinstance(structured, dict):
            raise ValueError("Document Intelligence returned no structured content")
        return structured
