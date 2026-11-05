"""Offline request-budget and original-config isolation checks."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from chat_generation import EVIDENCE_SYSTEM_INSTRUCTION, bounded_client
from generation import generate_structured

try:
    from google.genai import types
except ImportError:
    types = None


class LazyProxyTests(unittest.TestCase):
    def test_wrapping_an_object_fixture_does_not_read_models_eagerly(self):
        proxy = bounded_client(object(), 12_000)
        self.assertTrue(callable(proxy.models.generate_content))

    def test_invalid_budgets_are_local_errors(self):
        for timeout in [0, -1, True, 1.5, None]:
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                bounded_client(object(), timeout)


@unittest.skipIf(types is None, 'Google SDK unavailable in this isolated runner')
class GenerationConfigTests(unittest.TestCase):
    def test_each_call_clones_the_configuration_without_changing_schema_or_tools(self):
        seen = []
        client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kwargs: seen.append(kwargs) or SimpleNamespace(text='{}')))
        config = types.GenerateContentConfig(temperature=0.9, response_mime_type='application/json',
            response_json_schema={'type': 'object'}, http_options=types.HttpOptions(timeout=95_000,
                retry_options=types.HttpRetryOptions(attempts=4)))
        original = config.model_dump()
        proxy = bounded_client(client, 14_000)
        proxy.models.generate_content(model='fixture-model', contents='fixture', config=config)
        proxy.models.generate_content(model='fixture-model', contents='fixture', config=config)
        self.assertEqual(config.model_dump(), original)
        self.assertIsNot(seen[0]['config'], config)
        self.assertIsNot(seen[0]['config'], seen[1]['config'])
        self.assertIsNot(seen[0]['config'].http_options, config.http_options)
        self.assertEqual(seen[0]['config'].http_options.timeout, 14_000)
        self.assertEqual(seen[0]['config'].http_options.retry_options.attempts, 1)
        self.assertEqual(seen[0]['config'].temperature, 0.2)
        self.assertEqual(seen[0]['config'].system_instruction, EVIDENCE_SYSTEM_INSTRUCTION)
        self.assertEqual(seen[0]['config'].response_json_schema, config.response_json_schema)
        self.assertIsNone(seen[0]['config'].tools)

    def test_existing_shorter_timeout_is_preserved_and_large_budget_caps_at_45_seconds(self):
        seen = []
        client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kwargs: seen.append(kwargs) or SimpleNamespace(text='{}')))
        bounded_client(client, 99_000).models.generate_content(model='fixture', contents='x',
            config=types.GenerateContentConfig(http_options=types.HttpOptions(timeout=95_000)))
        bounded_client(client, 12_000).models.generate_content(model='fixture', contents='x',
            config=types.GenerateContentConfig(http_options=types.HttpOptions(timeout=5000)))
        self.assertEqual(seen[0]['config'].http_options.timeout, 45_000)
        self.assertEqual(seen[1]['config'].http_options.timeout, 5000)

    def test_real_four_argument_helper_success_uses_the_request_cap(self):
        seen = []
        client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kwargs: seen.append(kwargs) or SimpleNamespace(text='{}')))
        result, model = generate_structured(bounded_client(client, 9000), 'fixture', {'type': 'object'}, 'fixture-primary')
        self.assertEqual(model, 'fixture-primary')
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]['config'].http_options.timeout, 9000)
        self.assertEqual(seen[0]['config'].http_options.retry_options.attempts, 1)

    def test_real_helper_fallback_preserves_model_calls_and_bounds_both_configs(self):
        seen = []
        class CapacityError(Exception):
            code = 503
        def generate(**kwargs):
            seen.append(kwargs)
            if len(seen) == 1:
                raise CapacityError('offline fixture')
            return SimpleNamespace(text='{}')
        client = SimpleNamespace(models=SimpleNamespace(generate_content=generate))
        with patch.dict(os.environ, {'GEMINI_FALLBACK_MODEL': 'fixture-fallback'}):
            result, model = generate_structured(bounded_client(client, 11_000), 'fixture', {'type': 'object'}, 'fixture-primary')
        self.assertEqual([item['model'] for item in seen], ['fixture-primary', 'fixture-fallback'])
        self.assertEqual(model, 'fixture-fallback')
        self.assertTrue(all(item['config'].http_options.timeout == 11_000 for item in seen))
        self.assertTrue(all(item['config'].http_options.retry_options.attempts == 1 and item['config'].tools is None for item in seen))
        self.assertIsNot(seen[0]['config'], seen[1]['config'])
