from httpx import AsyncClient


async def test_health(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["X-Request-ID"]


async def test_ready(client: AsyncClient) -> None:
    response = await client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "dependencies": [{"name": "database", "status": "ok", "detail": None}],
    }


async def test_run_contract(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/run",
        json={"operation": "parse_resume", "payload": {"document_id": "example"}},
    )
    assert response.status_code == 501
    assert "not enabled" in response.json()["detail"]


async def test_run_rejects_unknown_operation(client: AsyncClient) -> None:
    response = await client.post("/api/v1/run", json={"operation": "invent_scores"})
    assert response.status_code == 422
