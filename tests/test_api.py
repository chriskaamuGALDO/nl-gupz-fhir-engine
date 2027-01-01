"""API scope and conversion endpoint tests."""

from fastapi.testclient import TestClient

from src.api.main import app

client = TestClient(app)


def test_bundle_requires_scope() -> None:
    assert client.get("/Bundle").status_code == 401
    response = client.get("/Bundle", headers={"Authorization": "Bearer patient/*.read"})
    assert response.status_code == 403


def test_bundle_accepts_required_scope(tmp_path, monkeypatch) -> None:
    from src.api import main

    monkeypatch.setattr(main, "BUNDLE_DIR", tmp_path)
    response = client.get("/Bundle", headers={"Authorization": "Bearer Bundle.read"})
    assert response.status_code == 200
    assert response.json()["type"] == "searchset"


def test_convert_rejects_invalid_input() -> None:
    response = client.post("/convert", json={"data": {"patient": {}, "clinical": {}}})
    assert response.status_code == 422
    assert "BSN" in response.json()["detail"]
