import importlib
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch


class LLMProviderTests(unittest.TestCase):
    def _reload_llm(self):
        module_name = "app.core.llm"
        module = importlib.import_module(module_name)
        return importlib.reload(module)

    def test_openai_provider_skips_openrouter_free_lookup(self):
        with patch.dict(
            os.environ,
            {
                "AI_PROVIDER": "openai",
                "OPENAI_API_KEY": "test-openai-key",
                "OPENAI_MODEL": "gpt-4o-mini",
            },
            clear=False,
        ):
            llm = self._reload_llm()
            with (
                patch.object(llm, "get_free_models") as get_free_models,
                patch.object(llm.client.chat.completions, "create") as create,
            ):
                create.return_value = SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))]
                )
                result = llm.generate_chat_completion([{"role": "user", "content": "hi"}])

        get_free_models.assert_not_called()
        create.assert_called_once()
        self.assertEqual("ok", result)

    def test_openrouter_provider_uses_free_lookup_by_default(self):
        with patch.dict(
            os.environ,
            {
                "AI_PROVIDER": "openrouter",
                "OPENROUTER_API_KEY": "test-openrouter-key",
            },
            clear=False,
        ):
            llm = self._reload_llm()
            with (
                patch.object(llm, "get_free_models", return_value=[{"id": "model-a:free"}]) as get_free_models,
                patch.object(llm.client.chat.completions, "create") as create,
            ):
                create.return_value = SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))]
                )
                result = llm.generate_chat_completion([{"role": "user", "content": "hi"}])

        get_free_models.assert_called_once()
        create.assert_called_once()
        self.assertEqual("ok", result)


if __name__ == "__main__":
    unittest.main()
