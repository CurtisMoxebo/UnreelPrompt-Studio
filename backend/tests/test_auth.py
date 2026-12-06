"""Regression tests for user registration, login, and JWT authentication."""

from __future__ import annotations

import jwt
from fastapi.testclient import TestClient

from app.config import get_settings


def test_register_login_and_me(client: TestClient) -> None:
    reg = client.post(
        "/auth/register",
        json={"email": "curtis@example.com", "username": "curtis", "password": "Password123!"},
    )
    assert reg.status_code == 201
    data = reg.json()
    assert data["user"]["email"] == "curtis@example.com"
    assert data["user"]["username"] == "curtis"
    assert data["access_token"]

    # JWT token must never expire (no 'exp' claim)
    decoded = jwt.decode(
        data["access_token"],
        get_settings().secret_key,
        algorithms=[get_settings().jwt_algorithm],
        options={"verify_exp": False},
    )
    assert "exp" not in decoded

    # Duplicate email fails
    dup = client.post(
        "/auth/register",
        json={"email": "curtis@example.com", "username": "curtis2", "password": "Password123!"},
    )
    assert dup.status_code == 409

    # Login succeeds
    login = client.post(
        "/auth/login",
        json={"email": "curtis@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    # /auth/me returns profile
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "curtis"


def test_invalid_login_and_unauthenticated_access(client: TestClient) -> None:
    client.post(
        "/auth/register",
        json={"email": "bob@example.com", "username": "bob", "password": "Password123!"},
    )
    bad = client.post(
        "/auth/login",
        json={"email": "bob@example.com", "password": "WrongPassword"},
    )
    assert bad.status_code == 401

    assert client.get("/auth/me").status_code == 401
    assert client.get("/videos").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"}).status_code == 401
