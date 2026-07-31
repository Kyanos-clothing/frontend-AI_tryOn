import base64
import os
import unittest
from io import BytesIO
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


class TryOnEndpointTest(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True)
    def test_requires_both_images(self):
        response = self.client.post(
            "/api/v1/try-ons",
            data={
                "person_image": (BytesIO(b"person"), "person.jpg"),
                "prompt": "Apply the garment to the person.",
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "missing_image")
        self.assertIn("garment_image", response.get_json()["error"]["message"])

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True)
    def test_rejects_unsupported_image_type(self):
        response = self.client.post(
            "/api/v1/try-ons",
            data={
                "person_image": (BytesIO(b"person"), "person.gif", "image/gif"),
                "garment_image": (BytesIO(b"garment"), "garment.png", "image/png"),
                "prompt": "Apply the garment to the person.",
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 415)
        self.assertEqual(response.get_json()["error"]["code"], "unsupported_image_type")

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True)
    def test_requires_client_prompt(self):
        response = self.client.post(
            "/api/v1/try-ons",
            data={
                "person_image": (BytesIO(b"person"), "person.jpg", "image/jpeg"),
                "garment_image": (BytesIO(b"garment"), "garment.png", "image/png"),
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "invalid_prompt")

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True)
    @patch("app.genai.Client")
    def test_sends_person_and_garment_to_gemini(self, client_class):
        interaction = SimpleNamespace(
            steps=[
                SimpleNamespace(
                    type="model_output",
                    content=[
                        SimpleNamespace(
                            type="image",
                            data=base64.b64encode(b"try-on-result").decode("ascii"),
                        )
                    ],
                )
            ]
        )
        client_class.return_value.interactions.create.return_value = interaction

        response = self.client.post(
            "/api/v1/try-ons",
            data={
                "person_image": (BytesIO(b"person-bytes"), "person.jpg", "image/jpeg"),
                "garment_image": (BytesIO(b"garment-bytes"), "garment.png", "image/png"),
                "prompt": "Keep the shoes unchanged.",
                "image_size": "2K",
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["status"], "completed")
        self.assertEqual(body["model"], "models/gemini-3.1-flash-image")
        self.assertTrue(body["output"]["images"][0]["data_url"].startswith("data:image/png;base64,"))

        call = client_class.return_value.interactions.create.call_args.kwargs
        self.assertEqual(call["input"][0]["text"], "Keep the shoes unchanged.")
        self.assertEqual(call["input"][1]["mime_type"], "image/jpeg")
        self.assertEqual(base64.b64decode(call["input"][1]["data"]), b"person-bytes")
        self.assertEqual(call["input"][2]["mime_type"], "image/png")
        self.assertEqual(base64.b64decode(call["input"][2]["data"]), b"garment-bytes")
        self.assertEqual(call["response_format"][1]["image_size"], "2K")


if __name__ == "__main__":
    unittest.main()