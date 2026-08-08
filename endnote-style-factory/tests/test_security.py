from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from endnote_style_factory.api import create_app
from endnote_style_factory.models import LLMConfig, TemplateSegment
from endnote_style_factory.preview import render_preview_html
from endnote_style_factory.validator import validate_style_spec


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:11434",
        "http://localhost:11434",
        "http://10.0.0.12:11434",
        "http://192.168.10.4:1234",
        "http://[::1]:11434",
        "http://ollama:11434",
        "https://model-server.local:443",
        "https://llm.home.arpa:443",
    ],
)
def test_local_llm_endpoints_are_allowed(url):
    config = LLMConfig(base_url=url)
    assert config.base_url == url.rstrip("/")
    assert config.allow_remote_endpoint is False


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com/v1",
        "https://models.example.org",
        "http://8.8.8.8:11434",
    ],
)
def test_public_llm_endpoint_is_blocked_without_opt_in(url):
    with pytest.raises(ValidationError, match="non-local LLM endpoint blocked"):
        LLMConfig(base_url=url)


def test_public_llm_endpoint_requires_explicit_opt_in():
    config = LLMConfig(base_url="https://models.example.org", allow_remote_endpoint=True)
    assert config.allow_remote_endpoint is True


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/model",
        "ftp://localhost/model",
        "http://user:password@localhost:11434",
        "http://localhost:11434?token=secret",
        "http://localhost:11434/#fragment",
    ],
)
def test_malformed_or_credentialed_llm_endpoint_is_rejected(url):
    with pytest.raises(ValidationError):
        LLMConfig(base_url=url, allow_remote_endpoint=True)


def test_api_rejects_public_llm_endpoint_before_network_call():
    response = TestClient(create_app()).post(
        "/api/llm/models",
        json={
            "provider": "ollama",
            "base_url": "https://models.example.org",
            "model": "qwen",
            "api_key": None,
            "timeout_seconds": 5,
            "temperature": 0,
            "max_context_chars": 4000,
            "verify_tls": True,
            "allow_remote_endpoint": False,
        },
    )
    assert response.status_code == 422


def test_preview_escapes_untrusted_style_content(spec):
    spec.metadata.style_name = '<img src=x onerror="alert(1)">'
    spec.templates[0].segments.append(
        TemplateSegment(kind="literal", text="<script>alert('x')</script>")
    )
    html = render_preview_html(spec, validate_style_spec(spec, strict=False))
    assert "<script>alert('x')</script>" not in html
    assert '<img src=x onerror="alert(1)">' not in html
    assert "&lt;script&gt;alert" in html
    assert "&lt;img src=x onerror=&#34;alert(1)&#34;&gt;" in html


def test_frontend_uses_text_nodes_and_sandbox(project_root: Path):
    script = (project_root / "src/endnote_style_factory/static/app.js").read_text(encoding="utf-8")
    page = (project_root / "src/endnote_style_factory/static/index.html").read_text(encoding="utf-8")
    assert "innerHTML" not in script
    assert 'id="preview-frame"' in page
    assert "sandbox" in page


def test_security_headers_are_applied():
    response = TestClient(create_app()).get("/")
    assert response.status_code == 200
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["cross-origin-resource-policy"] == "same-origin"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_interactive_api_docs_are_disabled():
    assert TestClient(create_app()).get("/api/docs").status_code == 404
