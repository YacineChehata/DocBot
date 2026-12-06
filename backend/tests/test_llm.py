"""Gestion des erreurs d'appel API (timeout, quota, clé absente) et validation des sorties."""
import json
from dataclasses import replace

import httpx
import pytest

from app.config import get_settings
from app.llm import (LLMAuthError, LLMClient, LLMConfigError, LLMOutputError, LLMQuotaError,
                     LLMTimeoutError, LLMUnavailableError, extract_json)
from app.schemas import FileDoc


def settings(**kw):
    base = replace(get_settings(), llm_provider="groq", llm_api_key="test-key", llm_base_url="https://llm.test/v1",
                   llm_model="test", llm_max_retries=2, llm_retry_base_delay=0)
    return replace(base, **kw)


def ok(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def client_with(handler, **kw) -> LLMClient:
    return LLMClient(settings(**kw), transport=httpx.MockTransport(handler), sleep=lambda _: None)


VALID_DOC = json.dumps({"summary": "Fichier utilitaire de démonstration.", "elements": []})


def test_missing_api_key():
    with pytest.raises(LLMConfigError) as e:
        client_with(lambda r: ok("{}"), llm_api_key="").chat([{"role": "user", "content": "x"}])
    assert "LLM_API_KEY" in e.value.message


def test_timeout_is_retried_then_reported():
    calls = []

    def handler(request):
        calls.append(1)
        raise httpx.ReadTimeout("trop long")

    with pytest.raises(LLMTimeoutError):
        client_with(handler).chat([])
    assert len(calls) == 3  # 1 appel + 2 relances


def test_quota_exceeded_after_retries():
    with pytest.raises(LLMQuotaError):
        client_with(lambda r: httpx.Response(429, json={"error": "rate limit"})).chat([])


def test_quota_recovers_on_retry():
    responses = iter([httpx.Response(429), ok("bonjour")])
    assert client_with(lambda r: next(responses)).chat([]) == "bonjour"


def test_invalid_key_not_retried():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(401)

    with pytest.raises(LLMAuthError):
        client_with(handler).chat([])
    assert len(calls) == 1


def test_server_error_and_network_error():
    with pytest.raises(LLMUnavailableError):
        client_with(lambda r: httpx.Response(503)).chat([])

    def down(request):
        raise httpx.ConnectError("refus")

    with pytest.raises(LLMUnavailableError):
        client_with(down).chat([])


def test_sends_key_model_and_json_mode():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return ok(VALID_DOC)

    client_with(handler).complete_json("sys", "user", FileDoc)
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"]["model"] == "test"
    assert seen["body"]["response_format"] == {"type": "json_object"}


def test_invalid_output_is_corrected_once():
    responses = iter([ok("Voici la doc : pas de JSON"), ok(f"```json\n{VALID_DOC}\n```")])
    doc = client_with(lambda r: next(responses)).complete_json("sys", "user", FileDoc)
    assert doc.summary.startswith("Fichier utilitaire")


def test_invalid_output_twice_raises():
    with pytest.raises(LLMOutputError):
        client_with(lambda r: ok('{"summary": "court"}')).complete_json("sys", "user", FileDoc)


def test_extract_json_variants():
    assert extract_json('Réponse : {"a": 1} fin') == {"a": 1}
    assert extract_json('```json\n{"a": [1, 2]}\n```') == {"a": [1, 2]}
    with pytest.raises(ValueError):
        extract_json("aucun json")


def test_refused_request_shows_provider_message():
    body = {"error": {"message": "The model `llama-3.3-70b-versatile` has been decommissioned", "code": "model_decommissioned"}}
    from app.llm import FATAL_ERRORS, LLMRequestError
    with pytest.raises(LLMRequestError) as e:
        client_with(lambda r: httpx.Response(400, json=body)).chat([])
    assert "decommissioned" in e.value.message and "LLM_MODEL" in e.value.message
    assert isinstance(e.value, FATAL_ERRORS)


def test_json_mode_failure_retries_without_json_mode():
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append("response_format" in body)
        if "response_format" in body:
            return httpx.Response(400, json={"error": {"message": "Failed to generate JSON", "code": "json_validate_failed"}})
        return ok(VALID_DOC)

    doc = client_with(handler).complete_json("sys", "user", FileDoc)
    assert doc.summary and seen == [True, False]


def test_default_groq_model_is_current():
    from app.config import PROVIDERS
    assert PROVIDERS["groq"][1] == "openai/gpt-oss-20b"


def test_plain_text_answer_uses_fallback():
    from app.schemas import ChatAnswer
    ans = client_with(lambda r: ok("La signature utilise **HMAC**.")).complete_json(
        "sys", "user", ChatAnswer, fallback=lambda raw: ChatAnswer(answer=raw, sources=[], found=True))
    assert ans.answer == "La signature utilise **HMAC**."


def test_sends_max_tokens_and_reasoning_effort():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return ok(VALID_DOC)

    client_with(handler, llm_reasoning_effort="low", llm_max_tokens=2048).complete_json("sys", "user", FileDoc)
    assert seen["reasoning_effort"] == "low" and seen["max_tokens"] == 2048
    seen.clear()
    client_with(handler, llm_reasoning_effort="").complete_json("sys", "user", FileDoc)
    assert "reasoning_effort" not in seen
