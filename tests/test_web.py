"""Тесты web-сайдкара: health/describe, авторизация по токену, отдача GUI."""

from __future__ import annotations

from fastapi.testclient import TestClient

from imap_kit.web import create_app

TOKEN = "test-token"
client = TestClient(create_app(TOKEN))


def test_index_served() -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "imap-kit" in resp.text


def test_health_is_public() -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_describe_requires_token() -> None:
    assert client.get("/api/describe").status_code == 401
    resp = client.get("/api/describe", headers={"X-Token": TOKEN})
    assert resp.status_code == 200
    assert resp.json()["tool"] == "imap-kit"


def test_operations_require_token() -> None:
    resp = client.post("/api/size", json={"host": "x", "user": "y", "password": "z"})
    assert resp.status_code == 401
