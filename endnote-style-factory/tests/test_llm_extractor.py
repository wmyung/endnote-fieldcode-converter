from __future__ import annotations

import json
from pathlib import Path

import pytest

from endnote_style_factory.extractor import extract_style_spec, select_relevant_lines
from endnote_style_factory.ingest import ingest_text
from endnote_style_factory.llm import LLMError, MockClient, parse_json_response
from endnote_style_factory.models import ExtractRequest, LLMConfig


def test_parse_json_response_plain():
    assert parse_json_response('{"a": 1}') == {"a": 1}


def test_parse_json_response_fenced():
    assert parse_json_response('```json\n{"a": 1}\n```') == {"a": 1}


def test_parse_json_response_embedded():
    assert parse_json_response('Result follows: {"a": {"b": 2}} trailing') == {"a": {"b": 2}}


def test_parse_json_response_incomplete_raises():
    with pytest.raises(LLMError):
        parse_json_response('{"a":')


def test_mock_client_rejects_file_paths(tmp_path):
    path = tmp_path / "value.json"
    path.write_text('{"x": 2}', encoding="utf-8")
    client = MockClient(LLMConfig(provider="mock", model=str(path)))
    with pytest.raises(LLMError, match="file paths are not allowed"):
        client.generate_json(system="", user="", schema={})


def test_relevance_selection_retains_reference_section():
    text = "\n".join([f"Noise {i}" for i in range(200)] + ["References", "Journal article: Kim K. Title. 2025;1:2."])
    document = ingest_text(text)
    selected = select_relevant_lines(document, 1000)
    assert "References" in selected
    assert "Journal article" in selected


def test_mock_extraction_adds_source_hash(spec):
    source = ingest_text((__import__("pathlib").Path("examples/example-guidelines.txt")).read_text())
    config = LLMConfig(provider="mock", model=json.dumps(spec.model_dump(mode="json")))
    result = extract_style_spec(ExtractRequest(document=source, llm=config, strict=True))
    assert source.sha256 in result.source_hashes
    assert not result.unresolved


def test_evidence_mismatch_becomes_unresolved(spec):
    source = ingest_text((__import__("pathlib").Path("examples/example-guidelines.txt")).read_text())
    value = spec.model_dump(mode="json")
    value["citation"]["provenance"]["evidence"][0]["quote"] = "This quote is absent"
    config = LLMConfig(provider="mock", model=json.dumps(value))
    result = extract_style_spec(ExtractRequest(document=source, llm=config, strict=True))
    assert any("does not occur" in item for item in result.unresolved)


def test_extraction_verifies_example_evidence(spec):
    from endnote_style_factory.extractor import _verify_evidence

    document = ingest_text(Path("examples/example-guidelines.txt").read_text(encoding="utf-8"))
    spec.examples[0].evidence.quote = "invented reference example"
    problems = _verify_evidence(spec, document)
    assert any("examples[0].evidence" in item for item in problems)


def test_local_server_base_paths_are_not_duplicated():
    from endnote_style_factory.llm import OllamaClient, OpenAICompatibleClient

    ollama = OllamaClient(LLMConfig(provider="ollama", base_url="http://localhost:11434/api"))
    assert ollama._url("/api/chat") == "http://localhost:11434/api/chat"
    compatible = OpenAICompatibleClient(
        LLMConfig(provider="openai_compatible", base_url="http://localhost:1234/v1")
    )
    assert compatible._url("/v1/chat/completions") == "http://localhost:1234/v1/chat/completions"
    assert compatible._url("/v1/models") == "http://localhost:1234/v1/models"


class _FakeResponse:
    def __init__(self, body, status_code=200):
        self._body = body
        self.status_code = status_code

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            import httpx

            raise httpx.HTTPStatusError("failure", request=None, response=None)


class _FakeHTTPClient:
    calls = []
    response_body = {}

    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def post(self, url, json):
        type(self).calls.append(("POST", url, json, self.kwargs))
        return _FakeResponse(type(self).response_body)

    def get(self, url):
        type(self).calls.append(("GET", url, None, self.kwargs))
        return _FakeResponse(type(self).response_body)


def test_ollama_adapter_sends_json_schema(monkeypatch):
    from endnote_style_factory.llm import OllamaClient

    _FakeHTTPClient.calls = []
    _FakeHTTPClient.response_body = {"message": {"content": '{"ok": true}'}}
    monkeypatch.setattr("endnote_style_factory.llm.httpx.Client", _FakeHTTPClient)
    client = OllamaClient(LLMConfig(provider="ollama", model="local-model"))
    result = client.generate_json(system="system", user="user", schema={"type": "object"})
    assert result == {"ok": True}
    method, url, payload, _ = _FakeHTTPClient.calls[0]
    assert method == "POST" and url.endswith("/api/chat")
    assert payload["format"] == {"type": "object"}
    assert payload["stream"] is False


def test_openai_compatible_adapter_sends_structured_response_format(monkeypatch):
    from endnote_style_factory.llm import OpenAICompatibleClient

    _FakeHTTPClient.calls = []
    _FakeHTTPClient.response_body = {"choices": [{"message": {"content": '{"ok": true}'}}]}
    monkeypatch.setattr("endnote_style_factory.llm.httpx.Client", _FakeHTTPClient)
    client = OpenAICompatibleClient(
        LLMConfig(provider="openai_compatible", base_url="http://localhost:1234/v1", model="local")
    )
    result = client.generate_json(system="system", user="user", schema={"type": "object"})
    assert result == {"ok": True}
    method, url, payload, _ = _FakeHTTPClient.calls[0]
    assert method == "POST" and url == "http://localhost:1234/v1/chat/completions"
    assert payload["response_format"]["type"] == "json_schema"
    assert payload["response_format"]["json_schema"]["strict"] is True
