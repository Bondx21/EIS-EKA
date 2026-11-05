"""Structured Gemini calls with bounded model fallback and nonsecret diagnostics."""
import json
import os
from google.genai import types

DEFAULT_MODEL = 'gemini-3.5-flash-lite'
DEFAULT_FALLBACK = 'gemini-3.1-flash-lite'


def provider_reason(error):
    code = getattr(error, 'code', None)
    status = getattr(error, 'status', None)
    if code == 404 or status == 'NOT_FOUND':
        return 'model_unavailable'
    if code == 429 or status == 'RESOURCE_EXHAUSTED':
        return 'quota_exhausted'
    if code in {401, 403} or status in {'UNAUTHENTICATED', 'PERMISSION_DENIED'}:
        return 'provider_access_denied'
    if code == 400 or status == 'INVALID_ARGUMENT':
        return 'provider_request_invalid'
    if isinstance(code, int) and code >= 500:
        return 'provider_unavailable'
    return 'provider_error'


def diagnostic(operation, error, model=None):
    # Never log exception strings, raw provider bodies, questions, or credentials.
    code = getattr(error, 'code', None)
    payload = {'operation': operation, 'reason': provider_reason(error)}
    if isinstance(code, int):
        payload['http_status'] = code
    if model and isinstance(model, str) and len(model) <= 120:
        payload['model'] = model
    print(json.dumps(payload))
    return payload['reason']


def generate_structured(client, prompt, schema, model=None):
    model = model or DEFAULT_MODEL
    fallback = os.getenv('GEMINI_FALLBACK_MODEL', DEFAULT_FALLBACK).strip()
    config = types.GenerateContentConfig(response_mime_type='application/json',
                                         response_json_schema=schema, max_output_tokens=4096,
                                         http_options=types.HttpOptions(timeout=50000, retry_options=types.HttpRetryOptions(attempts=1)))
    try:
        return client.models.generate_content(model=model, contents=prompt, config=config), model
    except Exception as error:
        diagnostic('generation', error, model)
        if provider_reason(error) != 'model_unavailable' or not fallback or fallback == model:
            raise
    # Model unavailability only. Never work around quota, auth or invalid-schema failures.
    return client.models.generate_content(model=fallback, contents=prompt, config=config), fallback
