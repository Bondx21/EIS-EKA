"""Provider failures never become fabricated grounded answers."""
from types import SimpleNamespace
import pytest
from generation import generate_structured, provider_reason, diagnostic


class ProviderFailure(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__('private-provider-body-that-must-not-be-logged')


@pytest.mark.parametrize('code', [404, 503, 504])
def test_fallback_only_when_model_or_provider_capacity_is_unavailable(monkeypatch, code):
    monkeypatch.setenv('GEMINI_FALLBACK_MODEL', 'gemini-3.1-flash-lite')
    called = []
    def generate(**kwargs):
        called.append(kwargs)
        if len(called) == 1:
            raise ProviderFailure(code)
        return SimpleNamespace(text='{}')
    result, model = generate_structured(SimpleNamespace(models=SimpleNamespace(generate_content=generate)), 'fixture prompt', {'type': 'object'})
    assert model == 'gemini-3.1-flash-lite' and len(called) == 2
    assert called[0]['config'].temperature == 0.2
    assert called[0]['config'].http_options.timeout == 50000
    assert called[0]['config'].http_options.retry_options.attempts == 1


@pytest.mark.parametrize('code,reason', [(400, 'provider_request_invalid'), (403, 'provider_access_denied'), (429, 'quota_exhausted'), (500, 'provider_unavailable')])
def test_provider_failures_do_not_switch_models_or_leak_bodies(code, reason, capsys):
    called = []
    def generate(**kwargs):
        called.append(kwargs['model'])
        raise ProviderFailure(code)
    with pytest.raises(ProviderFailure):
        generate_structured(SimpleNamespace(models=SimpleNamespace(generate_content=generate)), 'private fixture query', {'type': 'object'})
    assert len(called) == 1 and provider_reason(ProviderFailure(code)) == reason
    text = capsys.readouterr().out
    assert 'private-provider-body' not in text and 'private fixture query' not in text
    assert reason in text


def test_failed_fallback_reports_the_actual_model_without_secrets(monkeypatch, capsys):
    monkeypatch.setenv('GEMINI_FALLBACK_MODEL', 'gemini-3.1-flash-lite')
    called = []
    def generate(**kwargs):
        called.append(kwargs['model'])
        raise ProviderFailure(503)
    with pytest.raises(ProviderFailure) as failure:
        generate_structured(SimpleNamespace(models=SimpleNamespace(generate_content=generate)), 'private fixture prompt', {'type': 'object'})
    diagnostic('generation_failed', failure.value, 'gemini-3.5-flash-lite')
    assert called == ['gemini-3.5-flash-lite', 'gemini-3.1-flash-lite']
    output = capsys.readouterr().out
    assert 'private-provider-body' not in output and 'private fixture prompt' not in output
    import json
    events = [json.loads(line) for line in output.splitlines()]
    assert events[-1]['model'] == 'gemini-3.1-flash-lite'
    assert events[-2]['operation'] == 'generation_fallback'


def test_request_budget_limits_both_attempts(monkeypatch):
    monkeypatch.setenv('GEMINI_FALLBACK_MODEL', 'gemini-3.1-flash-lite')
    timeouts = []
    def generate(**kwargs):
        timeouts.append(kwargs['config'].http_options.timeout)
        if len(timeouts) == 1:
            raise ProviderFailure(503)
        return SimpleNamespace(text='{}')
    generate_structured(SimpleNamespace(models=SimpleNamespace(generate_content=generate)), 'prompt', {'type': 'object'}, timeout_ms=20000)
    assert timeouts == [20000, 20000]


def test_google_key_error_is_distinguished_from_a_bad_generation_request():
    error = ProviderFailure(400)
    error.details = {'error': {'details': [{'reason': 'API_KEY_INVALID'}]}}
    assert provider_reason(error) == 'provider_access_denied'
    error.details = {'error': {'details': [{'field': 'generationConfig'}]}}
    assert provider_reason(error) == 'provider_request_invalid'
