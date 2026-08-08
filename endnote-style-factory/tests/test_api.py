from __future__ import annotations

import json

from fastapi.testclient import TestClient

from endnote_style_factory.api import create_app

from .helpers import synthetic_ens_bytes


def client():
    return TestClient(create_app())


def test_health_endpoint():
    response = client().get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ingest_endpoint():
    response = client().post(
        "/api/ingest",
        json={"kind": "text", "url": None, "text": "References\nExample", "title": "Rules"},
    )
    assert response.status_code == 200
    assert response.json()["lines"] == ["References", "Example"]


def test_validate_endpoint(spec):
    response = client().post("/api/validate", json={"spec": spec.model_dump(mode="json"), "strict": True})
    assert response.status_code == 200
    assert response.json()["passed"] is True


def test_preview_endpoint(spec):
    response = client().post("/api/preview", json={"spec": spec.model_dump(mode="json"), "records": []})
    assert response.status_code == 200
    assert spec.metadata.style_name in response.text


def test_seed_upload_endpoint():
    response = client().post(
        "/api/seeds/upload",
        files={"file": ("seed.ens", synthetic_ens_bytes(), "application/octet-stream")},
    )
    assert response.status_code == 200
    assert response.json()["inspection"]["roundtrip_exact"] is True


def test_blueprint_compile_endpoint(spec):
    response = client().post(
        "/api/compile",
        json={
            "spec": spec.model_dump(mode="json"),
            "mode": "blueprint_only",
            "seed_token": None,
            "finalize_with_endnote": False,
            "endnote_executable": None,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert any(item["kind"] == "stylepack" for item in body["downloads"])


def test_artifact_token_download(spec):
    c = client()
    response = c.post(
        "/api/compile",
        json={
            "spec": spec.model_dump(mode="json"),
            "mode": "blueprint_only",
            "seed_token": None,
            "finalize_with_endnote": False,
            "endnote_executable": None,
        },
    )
    item = next(value for value in response.json()["downloads"] if value["kind"] == "stylepack")
    download = c.get(item["url"])
    assert download.status_code == 200
    assert download.content.startswith(b"PK")


def test_unknown_artifact_token_is_404():
    assert client().get("/api/artifacts/not-a-token").status_code == 404


def test_web_compile_rejects_arbitrary_seed_path(spec):
    response = client().post(
        "/api/compile",
        json={
            "spec": spec.model_dump(mode="json"),
            "mode": "blueprint_only",
            "seed_token": None,
            "seed_path": "/etc/passwd",
            "finalize_with_endnote": False,
            "endnote_executable": None,
        },
    )
    assert response.status_code == 422


def test_source_upload_is_stream_limited():
    payload = b"x" * (10 * 1024 * 1024 + 1)
    response = client().post(
        "/api/ingest/file",
        files={"file": ("oversize.txt", payload, "text/plain")},
    )
    assert response.status_code == 413


def test_health_does_not_disclose_workspace_path():
    body = client().get("/api/health").json()
    assert "workspace" not in body
    assert body["workspace_ready"] is True
