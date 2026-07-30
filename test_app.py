import base64
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app import app


class GenerateEndpointTest(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()

    def test_rejects_empty_prompt(self):
        response = self.client.post("/api/v1/generations", json={"prompt": "  "})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "invalid_prompt")
        self.assertTrue(response.headers["X-Request-ID"])

    @patch.dict(os.environ, {}, clear=True)
    def test_reports_missing_api_key(self):
        response = self.client.post("/api/v1/generations", json={"prompt": "A red chair"})

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["error"]["code"], "service_not_configured")

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True)
    def test_rejects_invalid_temperature(self):
        response = self.client.post(
            "/api/v1/generations",
            json={"prompt": "A red chair", "temperature": "warm"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "invalid_temperature")

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True)
    @patch("app.genai.Client")
    def test_returns_model_text_and_image(self, client_class):
        interaction = SimpleNamespace(
            steps=[
                SimpleNamespace(
                    type="model_output",
                    content=[
                        SimpleNamespace(type="text", text="Rendered concept"),
                        SimpleNamespace(
                            type="image",
                            data=base64.b64encode(b"png-data").decode("ascii"),
                        ),
                    ],
                )
            ]
        )
        client_class.return_value.interactions.create.return_value = interaction

        response = self.client.post(
            "/api/v1/generations",
            json={"prompt": "A red chair", "temperature": 1.2, "image_size": "2K"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["status"], "completed")
        self.assertEqual(body["output"]["text"], "Rendered concept")
        self.assertTrue(body["output"]["images"][0]["data_url"].startswith("data:image/png;base64,"))
        self.assertEqual(response.headers["X-Request-ID"], body["id"])
        client_class.return_value.interactions.create.assert_called_once_with(
            model="models/gemini-3.1-flash-lite-image",
            input="A red chair",
            generation_config={
                "temperature": 1.2,
                "max_output_tokens": 65536,
                "top_p": 0.95,
                "thinking_level": "minimal",
                "image_config": {"image_size": "2K"},
            },
            response_modalities=["image", "text"],
        )

    def test_health_reports_service_state(self):
        response = self.client.get("/api/v1/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")
        self.assertIn("gemini_configured", response.get_json())


if __name__ == "__main__":
    unittest.main()