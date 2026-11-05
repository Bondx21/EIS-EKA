"""Provider failures never become fabricated grounded answers."""
from types import SimpleNamespace
import pytest
from generation import generate_structured, provider_reason, diagnostic


class ProviderFailure(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__('private-provider-body-that-must-not-be-logged')


def test_fallback_only_when_model_is_unavailable(monkeypatch):
    monkeypatch.setenv('GEMINI_FALLBACK_MODEL', 'gemini-3.1-flash-lite')
    called = []
    def generate(**kwargs):
        called.append(kwargs)
        if len(called) == 1:
            raise ProviderFailure(404)
        return SimpleNamespace(text='{}')
    result, model = generate_structured(SimpleNamespace(models=SimpleNamespace(generate_content=generate)), 'fixture prompt', {'type': 'object'})
    assert model == 'gemini-3.1-flash-lite' and len(called) == 2
    assert called[0]['config'].temperature is None
    assert called[0]['config'].http_options.timeout == 50000
    assert called[0]['config'].http_options.retry_options.attempts == 1


@pytest.mark.parametrize('code,reason', [(400, 'provider_request_invalid'), (403, 'provider_access_denied'), (429, 'quota_exhausted'), (503, 'provider_unavailable')])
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
