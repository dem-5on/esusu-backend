import sys
import pytest
import jwt
import httpx
from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi import FastAPI, Request, Response

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.v1.routes import auth as auth_routes
from app.core import dependencies as auth_dependencies
from app.core.config import settings
from app.core.security import TokenExpiredError
from app.schemas.auth import AuthUser, LoginRequest, SessionRequest


def make_auth_app() -> FastAPI:
    app = FastAPI()
    app.include_router(auth_routes.router, prefix="/api/v1/auth")
    return app


def make_access_token(*, user_id: str = "user-1", email: str = "verified@example.com") -> str:
    return jwt.encode(
        {
            "sub": user_id,
            "email": email,
            "aud": "authenticated",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        settings.SUPABASE_JWT_SECRET,
        algorithm="HS256",
    )


def make_request(*, method: str = "POST", path: str = "/", cookies: dict[str, str] | None = None) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if cookies:
        cookie_header = "; ".join(f"{key}={value}" for key, value in cookies.items())
        headers.append((b"cookie", cookie_header.encode("utf-8")))

    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": method,
        "path": path,
        "raw_path": path.encode("utf-8"),
        "scheme": "http",
        "query_string": b"",
        "headers": headers,
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }
    return Request(scope)


def header_values(response: Response, header_name: bytes) -> list[str]:
    return [
        value.decode("utf-8")
        for key, value in response.raw_headers
        if key == header_name
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["send-otp", "verify-otp"])
async def test_public_user_id_otp_routes_are_not_exposed(path):
    transport = httpx.ASGITransport(app=make_auth_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            f"/api/v1/auth/{path}",
            json={"user_id": "someone-elses-id", "otp": "123456"},
        )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_login_sets_access_and_refresh_cookies(monkeypatch):
    monkeypatch.setattr(auth_routes, "get_supabase_anon", lambda: object())
    monkeypatch.setattr(
        auth_routes.auth_service,
        "login_user",
        lambda _client, _email, _password: (
            AuthUser(
                id="user-1",
                email="user@example.com",
                full_name="Test User",
                phone="233501234567",
            ),
            "access-123",
            "refresh-123",
        ),
    )

    response = Response()
    result = await auth_routes.login(
        make_request(path="/api/v1/auth/login"),
        LoginRequest(email="user@example.com", password="secret123"),
        response,
    )

    assert result.user.id == "user-1"
    set_cookies = header_values(response, b"set-cookie")
    assert any("access_token=access-123" in cookie for cookie in set_cookies)
    assert any("refresh_token=refresh-123" in cookie for cookie in set_cookies)
    assert all("Max-Age=7200" in cookie for cookie in set_cookies)


@pytest.mark.asyncio
async def test_session_endpoint_sets_both_cookies(monkeypatch):
    monkeypatch.setattr(auth_routes, "verify_supabase_token", lambda token: {"sub": "user-1"} if token == "access-456" else None)

    response = Response()
    result = await auth_routes.set_session(
        SessionRequest(access_token="access-456", refresh_token="refresh-456"),
        response,
    )

    assert result["success"] is True
    set_cookies = header_values(response, b"set-cookie")
    assert any("access_token=access-456" in cookie for cookie in set_cookies)
    assert any("refresh_token=refresh-456" in cookie for cookie in set_cookies)


@pytest.mark.asyncio
async def test_logout_clears_access_and_refresh_cookies():
    response = Response()
    result = await auth_routes.logout(response)

    assert result["success"] is True
    set_cookies = header_values(response, b"set-cookie")
    assert any("access_token=" in cookie and "Max-Age=0" in cookie for cookie in set_cookies)
    assert any("refresh_token=" in cookie and "Max-Age=0" in cookie for cookie in set_cookies)


@pytest.mark.asyncio
async def test_dependency_refreshes_expired_access_token(monkeypatch):
    def fake_verify(token: str):
        if token == "expired-access":
            raise TokenExpiredError("Session expired. Please log in again.")
        if token == "fresh-access":
            return {"sub": "user-1", "email": "user@example.com"}
        raise AssertionError(f"Unexpected token: {token}")

    monkeypatch.setattr(auth_dependencies, "verify_supabase_token", fake_verify)
    monkeypatch.setattr(auth_dependencies, "create_client", lambda _url, _key: object())
    monkeypatch.setattr(
        auth_dependencies.auth_service,
        "refresh_user_session",
        lambda _client, refresh_token: (
            "fresh-access",
            "fresh-refresh",
        ) if refresh_token == "refresh-789" else (_ for _ in ()).throw(AssertionError("Unexpected refresh token")),
    )

    response = Response()
    payload = await auth_dependencies.get_current_user_payload(
        make_request(
            method="GET",
            path="/api/v1/auth/me",
            cookies={
                "access_token": "expired-access",
                "refresh_token": "refresh-789",
            },
        ),
        response,
        credentials=None,
    )

    assert payload["sub"] == "user-1"
    set_cookies = header_values(response, b"set-cookie")
    assert any("access_token=fresh-access" in cookie for cookie in set_cookies)
    assert any("refresh_token=fresh-refresh" in cookie for cookie in set_cookies)


@pytest.mark.asyncio
async def test_google_profile_check_rejects_unauthenticated_requests(monkeypatch):
    async def fake_get_pool():
        return object()

    async def fake_check_google_profile(_pool, _user_id):
        return {"id": "user-1", "full_name": "Test User"}

    monkeypatch.setattr(auth_routes, "get_pool", fake_get_pool)
    monkeypatch.setattr(auth_routes.auth_service, "check_google_profile", fake_check_google_profile)

    transport = httpx.ASGITransport(app=make_auth_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/auth/google/check-profile?user_id=user-1")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_google_profile_check_is_bound_to_authenticated_subject(monkeypatch):
    requested_user_ids: list[str] = []

    async def fake_get_pool():
        return object()

    async def fake_check_google_profile(_pool, user_id):
        requested_user_ids.append(user_id)
        return {"id": user_id, "full_name": "Test User"}

    monkeypatch.setattr(auth_routes, "get_pool", fake_get_pool)
    monkeypatch.setattr(auth_routes.auth_service, "check_google_profile", fake_check_google_profile)
    headers = {"Authorization": f"Bearer {make_access_token()}"}
    transport = httpx.ASGITransport(app=make_auth_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        own_response = await client.get(
            "/api/v1/auth/google/check-profile?user_id=user-1",
            headers=headers,
        )
        other_response = await client.get(
            "/api/v1/auth/google/check-profile?user_id=user-2",
            headers=headers,
        )

    assert own_response.status_code == 200
    assert own_response.json()["user"]["id"] == "user-1"
    assert other_response.status_code == 403
    assert requested_user_ids == ["user-1"]


@pytest.mark.asyncio
async def test_google_profile_completion_rejects_unauthenticated_requests(monkeypatch):
    async def fake_get_pool():
        return object()

    async def fake_complete_google_profile(*_args, **_kwargs):
        return {
            "id": "user-1",
            "email": "verified@example.com",
            "full_name": "Test User",
            "phone": "233501234567",
        }

    monkeypatch.setattr(auth_routes, "get_pool", fake_get_pool)
    monkeypatch.setattr(auth_routes.auth_service, "complete_google_profile", fake_complete_google_profile)

    transport = httpx.ASGITransport(app=make_auth_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/auth/google/complete-profile",
            json={
                "user_id": "user-1",
                "full_name": "Test User",
                "phone": "0501234567",
                "whatsapp": "0501234567",
                "email": "attacker@example.com",
            },
        )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_google_profile_completion_uses_verified_identity(monkeypatch):
    captured: dict = {}

    async def fake_get_pool():
        return object()

    async def fake_complete_google_profile(_pool, **kwargs):
        captured.update(kwargs)
        return {
            "id": kwargs["user_id"],
            "email": kwargs["email"],
            "full_name": kwargs["full_name"],
            "phone": kwargs["phone"],
        }

    monkeypatch.setattr(auth_routes, "get_pool", fake_get_pool)
    monkeypatch.setattr(auth_routes.auth_service, "complete_google_profile", fake_complete_google_profile)
    headers = {"Authorization": f"Bearer {make_access_token()}"}
    body = {
        "user_id": "user-1",
        "full_name": "Test User",
        "phone": "0501234567",
        "whatsapp": "0501234567",
        "email": "attacker@example.com",
    }

    transport = httpx.ASGITransport(app=make_auth_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        own_response = await client.post(
            "/api/v1/auth/google/complete-profile",
            headers=headers,
            json=body,
        )
        other_response = await client.post(
            "/api/v1/auth/google/complete-profile",
            headers=headers,
            json={**body, "user_id": "user-2"},
        )

    assert own_response.status_code == 201
    assert own_response.json()["user"]["email"] == "verified@example.com"
    assert captured["user_id"] == "user-1"
    assert captured["email"] == "verified@example.com"
    assert other_response.status_code == 403
