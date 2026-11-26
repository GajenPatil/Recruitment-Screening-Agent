from httpx import AsyncClient


async def test_register_login_and_refresh_flow(client: AsyncClient) -> None:
    credentials = {"email": "recruiter@example.test", "password": "correct-horse-battery"}
    registered = await client.post("/api/v1/auth/register", json=credentials)
    assert registered.status_code == 201
    assert registered.json()["role"] == "recruiter"

    duplicate = await client.post("/api/v1/auth/register", json=credentials)
    assert duplicate.status_code == 409

    invalid = await client.post(
        "/api/v1/auth/login",
        json={**credentials, "password": "incorrect-password"},
    )
    assert invalid.status_code == 401

    logged_in = await client.post("/api/v1/auth/login", json=credentials)
    assert logged_in.status_code == 200
    refreshed = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": logged_in.json()["refresh_token"]},
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"] != logged_in.json()["access_token"]


async def test_access_token_cannot_be_used_as_refresh_token(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "second@example.test", "password": "a-secure-password"},
    )
    refreshed = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": response.json()["access_token"]}
    )
    assert refreshed.status_code == 401
