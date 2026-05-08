import sys
import pytest
from pathlib import Path
from fastapi import Request, Response

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.v1.routes import auth as auth_routes
from app.core import dependencies as auth_dependencies
from app.core.security import TokenExpiredError
from app.schemas.auth import AuthUser, LoginRequest, SessionRequest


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
