import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))

import main
import pipeline


class PipelineConfigurationTests(unittest.TestCase):
    def test_analysis_requires_at_least_one_provider_key(self):
        with patch.dict(
            os.environ,
            {"GROQ_API_KEY": "", "GEMINI_API_KEY": ""},
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Set GROQ_API_KEY or GEMINI_API_KEY",
            ):
                pipeline.validate_ai_configuration()

    def test_groq_only_configuration_allows_api_start_without_gemini(self):
        with patch.dict(
            os.environ,
            {"GROQ_API_KEY": "test-key", "GEMINI_API_KEY": ""},
        ):
            with TestClient(main.app) as test_client:
                response = test_client.get("/health")

        self.assertEqual(response.status_code, 200)

    def test_api_startup_fails_clearly_without_analysis_provider(self):
        with patch.dict(
            os.environ,
            {"GROQ_API_KEY": "", "GEMINI_API_KEY": ""},
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "AI analysis is not configured",
            ):
                with TestClient(main.app):
                    pass

    def test_gemini_fallback_requires_its_key_with_a_clear_error(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            with self.assertRaisesRegex(
                RuntimeError,
                "GEMINI_API_KEY is required",
            ):
                pipeline._get_gemini_client()


if __name__ == "__main__":
    unittest.main()
