from httpx import AsyncClient


async def test_analytics_requires_authentication_and_returns_empty_overview(
    client: AsyncClient,
) -> None:
    unauthorized = await client.get("/api/v1/analytics/overview")
    assert unauthorized.status_code == 401
    registered = await client.post(
        "/api/v1/auth/register",
        json={"email": "analytics@example.test", "password": "analytics-password"},
    )
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    response = await client.get("/api/v1/analytics/overview", headers=headers)
    assert response.status_code == 200
    assert response.json()["jobs"] == 0
    assert response.json()["pipeline"][0] == {"name": "Documents", "value": 0}
    runtime = await client.get("/api/v1/settings/runtime", headers=headers)
    assert runtime.status_code == 200
    assert runtime.json()["environment"] == "test"
    assert "api_key" not in runtime.text.lower()
