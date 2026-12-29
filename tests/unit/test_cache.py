"""Unit tests for Redis AI response caching."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.schemas.ai import AIProcessRequest, AIProcessResponse
from app.services import cache


def _settings(provider: str = "groq", model: str = "openai/gpt-oss-120b") -> SimpleNamespace:
    return SimpleNamespace(ai_provider=provider, ai_model=model)


def _response(*, output_tokens: int = 12) -> AIProcessResponse:
    return AIProcessResponse(
        request_id="req-123",
        provider="groq",
        model="openai/gpt-oss-120b",
        output="Cached answer.",
        input_tokens=8,
        output_tokens=output_tokens,
        latency_ms=42.5,
    )


def test_cache_key_is_deterministic_and_sensitive_to_inputs(monkeypatch) -> None:
    monkeypatch.setattr(cache, "get_settings", lambda: _settings())
    base = AIProcessRequest(prompt="Explain retries.", system_prompt="Be brief.", temperature=0.5)

    same = AIProcessRequest(prompt="Explain retries.", system_prompt="Be brief.", temperature=0.5)
    diff_prompt = AIProcessRequest(
        prompt="Explain timeouts.", system_prompt="Be brief.", temperature=0.5
    )
    diff_system = AIProcessRequest(
        prompt="Explain retries.", system_prompt="Be detailed.", temperature=0.5
    )
    diff_temp = AIProcessRequest(
        prompt="Explain retries.", system_prompt="Be brief.", temperature=0.9
    )

    key = cache._key(base)
    assert key.startswith("ai:cache:")
    assert key == cache._key(same)
    assert key != cache._key(diff_prompt)
    assert key != cache._key(diff_system)
    assert key != cache._key(diff_temp)

    monkeypatch.setattr(cache, "get_settings", lambda: _settings(model="other-model"))
    assert key != cache._key(base)


def test_get_returns_none_when_redis_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(cache, "get_redis", lambda: None)

    result = cache.get(AIProcessRequest(prompt="Hello"))

    assert result is None


def test_get_returns_none_on_cache_miss(monkeypatch) -> None:
    redis_mock = MagicMock()
    redis_mock.get.return_value = None
    monkeypatch.setattr(cache, "get_redis", lambda: redis_mock)
    monkeypatch.setattr(cache, "get_settings", lambda: _settings())

    payload = AIProcessRequest(prompt="Hello")
    assert cache.get(payload) is None
    redis_mock.get.assert_called_once_with(cache._key(payload))


def test_get_deserializes_cached_response_on_hit(monkeypatch) -> None:
    expected = _response()
    redis_mock = MagicMock()
    redis_mock.get.return_value = json.dumps(expected.model_dump())
    monkeypatch.setattr(cache, "get_redis", lambda: redis_mock)
    monkeypatch.setattr(cache, "get_settings", lambda: _settings())

    payload = AIProcessRequest(prompt="Hello")
    result = cache.get(payload)

    assert result == expected
    redis_mock.get.assert_called_once_with(cache._key(payload))


def test_set_stores_non_fallback_response_with_ttl(monkeypatch) -> None:
    redis_mock = MagicMock()
    monkeypatch.setattr(cache, "get_redis", lambda: redis_mock)
    monkeypatch.setattr(cache, "get_settings", lambda: _settings())

    payload = AIProcessRequest(prompt="Hello")
    response = _response(output_tokens=15)

    cache.set(payload, response)

    redis_mock.setex.assert_called_once_with(
        cache._key(payload),
        cache.TTL_SECONDS,
        json.dumps(response.model_dump()),
    )


def test_set_skips_fallback_response_with_zero_output_tokens(monkeypatch) -> None:
    redis_mock = MagicMock()
    monkeypatch.setattr(cache, "get_redis", lambda: redis_mock)

    cache.set(AIProcessRequest(prompt="Hello"), _response(output_tokens=0))

    redis_mock.setex.assert_not_called()


def test_set_skips_silently_when_redis_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(cache, "get_redis", lambda: None)

    cache.set(AIProcessRequest(prompt="Hello"), _response(output_tokens=10))
