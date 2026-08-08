from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any

import httpx

from .models import LLMConfig, LLMProvider


class LLMError(RuntimeError):
    pass


class LocalLLMClient(ABC):
    def __init__(self, config: LLMConfig):
        self.config = config

    @abstractmethod
    def generate_json(self, *, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def list_models(self) -> list[str]:
        return []


def _extract_balanced_json(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped)
    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, dict):
            return stripped
    except json.JSONDecodeError:
        pass

    start = stripped.find("{")
    if start < 0:
        raise LLMError("The local model did not return a JSON object")
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(stripped)):
        char = stripped[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return stripped[start : index + 1]
    raise LLMError("The local model returned an incomplete JSON object")


def parse_json_response(text: str) -> dict[str, Any]:
    candidate = _extract_balanced_json(text)
    try:
        value = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise LLMError(f"Invalid JSON from local model: {exc}") from exc
    if not isinstance(value, dict):
        raise LLMError("The local model response must be a JSON object")
    return value


class OllamaClient(LocalLLMClient):
    def _url(self, path: str) -> str:
        base = self.config.base_url.rstrip("/")
        if base.endswith("/api") and path.startswith("/api/"):
            return f"{base}{path[4:]}"
        return f"{base}{path}"

    def generate_json(self, *, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        if not self.config.model:
            raise LLMError("No Ollama model was selected")
        payload = {
            "model": self.config.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "format": schema,
            "options": {"temperature": self.config.temperature},
        }
        try:
            with httpx.Client(
                timeout=self.config.timeout_seconds,
                verify=self.config.verify_tls,
            ) as client:
                response = client.post(self._url("/api/chat"), json=payload)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc
        body = response.json()
        content = body.get("message", {}).get("content")
        if not isinstance(content, str):
            raise LLMError("Ollama response did not contain message.content")
        return parse_json_response(content)

    def list_models(self) -> list[str]:
        try:
            with httpx.Client(timeout=10, verify=self.config.verify_tls) as client:
                response = client.get(self._url("/api/tags"))
                response.raise_for_status()
            return sorted(
                model.get("name", "")
                for model in response.json().get("models", [])
                if model.get("name")
            )
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise LLMError(f"Could not list Ollama models: {exc}") from exc


class OpenAICompatibleClient(LocalLLMClient):
    def _url(self, path: str) -> str:
        base = self.config.base_url.rstrip("/")
        if base.endswith("/v1") and path.startswith("/v1/"):
            return f"{base}{path[3:]}"
        return f"{base}{path}"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def generate_json(self, *, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        if not self.config.model:
            raise LLMError("No local server model was selected")
        endpoint = self._url("/v1/chat/completions")
        payload: dict[str, Any] = {
            "model": self.config.model,
            "temperature": self.config.temperature,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "journal_style_spec", "strict": True, "schema": schema},
            },
        }
        try:
            with httpx.Client(
                timeout=self.config.timeout_seconds,
                verify=self.config.verify_tls,
                headers=self._headers(),
            ) as client:
                response = client.post(endpoint, json=payload)
                if response.status_code in {400, 404, 415, 422}:
                    # Some local OpenAI-compatible servers implement chat completions but not
                    # response_format. The prompt still contains the full schema.
                    payload.pop("response_format", None)
                    response = client.post(endpoint, json=payload)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(f"OpenAI-compatible local server request failed: {exc}") from exc
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMError("Local server response did not contain choices[0].message.content") from exc
        if not isinstance(content, str):
            raise LLMError("Local server returned a non-text message")
        return parse_json_response(content)

    def list_models(self) -> list[str]:
        try:
            with httpx.Client(
                timeout=10,
                verify=self.config.verify_tls,
                headers=self._headers(),
            ) as client:
                response = client.get(self._url("/v1/models"))
                response.raise_for_status()
            return sorted(item["id"] for item in response.json().get("data", []) if item.get("id"))
        except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
            raise LLMError(f"Could not list local server models: {exc}") from exc


class MockClient(LocalLLMClient):
    """Test adapter. The model field must contain an inline JSON object.

    File-path loading is deliberately not supported because the web API must not expose an
    arbitrary local-file read primitive.
    """

    def generate_json(self, *, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        value = self.config.model.strip()
        if not value:
            raise LLMError("Mock provider requires inline JSON in the model field")
        if not value.startswith("{"):
            raise LLMError("Mock provider accepts inline JSON only; file paths are not allowed")
        return parse_json_response(value)


def build_llm_client(config: LLMConfig) -> LocalLLMClient:
    provider = LLMProvider(config.provider)
    if provider is LLMProvider.OLLAMA:
        return OllamaClient(config)
    if provider is LLMProvider.OPENAI_COMPATIBLE:
        return OpenAICompatibleClient(config)
    if provider is LLMProvider.MOCK:
        return MockClient(config)
    raise LLMError(f"Unsupported local LLM provider: {config.provider}")
