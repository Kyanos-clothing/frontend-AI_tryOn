from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from kyanos_tryon.try_on import TryOnOutput
from kyanos_tryon.webapp import MAX_IMAGE_BYTES, create_app


def image_bytes(image_format="PNG", size=(13, 17)):
    buffer = BytesIO()
    Image.new("RGB", size, "#006f5a").save(buffer, format=image_format)
    return buffer.getvalue()


def uploads():
    return {
        "person_image": ("person.jpg", image_bytes("JPEG"), "image/jpeg"),
        "garment_image": ("garment.png", image_bytes(size=(10, 20)), "image/png"),
    }


def test_studio_and_assets_are_available():
    with TestClient(create_app()) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "Virtual Try-On" in page.text
        assert client.get("/assets/styles.css").status_code == 200
        assert client.get("/assets/app.js").status_code == 200
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/api/v1/health").json()["models"] == []


def test_validates_two_images_without_a_model():
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/try-ons",
            files=uploads(),
            data={
                "prompt": "Wear the second image.",
                "image_size": "2k",
                "model": "experiment-a",
                "validate_only": True,
            },
        )

    assert response.status_code == 200
    result = response.json()
    assert response.headers["X-Request-ID"] == result["id"]
    assert result["status"] == "validated"
    assert result["output"] is None
    assert result["model"] == "experiment-a"
    assert result["image_size"] == "2K"
    assert (result["inputs"]["person"]["width"], result["inputs"]["person"]["height"]) == (13, 17)
    assert result["inputs"]["garment"]["height"] == 20


def test_generation_requires_a_registered_model():
    with TestClient(create_app()) as client:
        response = client.post("/api/v1/try-ons", files=uploads(), data={"prompt": "Try on"})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_not_configured"


def test_rejects_missing_image_and_blank_prompt():
    with TestClient(create_app()) as client:
        files = uploads()
        del files["garment_image"]
        response = client.post(
            "/api/v1/try-ons", files=files, data={"prompt": "Try on", "validate_only": True}
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "missing_image"

        response = client.post(
            "/api/v1/try-ons", files=uploads(), data={"prompt": "   ", "validate_only": True}
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "invalid_prompt"


def test_rejects_bad_image_data_and_oversized_upload():
    with TestClient(create_app()) as client:
        files = uploads()
        files["person_image"] = ("person.jpg", b"text", "image/jpeg")
        data = {"prompt": "Try on", "validate_only": True}
        response = client.post("/api/v1/try-ons", files=files, data=data)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_image"

        files["person_image"] = ("person.jpg", b"x" * (MAX_IMAGE_BYTES + 1), "image/jpeg")
        response = client.post("/api/v1/try-ons", files=files, data=data)
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "image_too_large"


def test_adapter_receives_the_exact_prompt_and_both_images():
    calls = []

    class TestAdapter:
        def generate(self, inputs):
            calls.append(inputs)
            return TryOnOutput(text="Example response", images=[])

    studio = create_app(models={"example-model": TestAdapter()})
    prompt = "  Keep the shoes unchanged.\n"
    with TestClient(studio) as client:
        assert client.get("/api/v1/health").json()["models"] == ["example-model"]
        validation = client.post(
            "/api/v1/try-ons", files=uploads(), data={"prompt": prompt, "validate_only": True}
        )
        assert validation.json()["status"] == "validated"
        assert not calls
        response = client.post(
            "/api/v1/try-ons",
            files=uploads(),
            data={"prompt": prompt, "image_size": "4K", "model": "example-model"},
        )

    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert response.json()["output"]["text"] == "Example response"
    assert calls[0].prompt == prompt
    assert calls[0].person.mime_type == "image/jpeg"
    assert calls[0].garment.mime_type == "image/png"
    assert calls[0].image_size == "4K"


def test_model_resolution_limits_apply_only_to_generation():
    class OneKAdapter:
        image_sizes = ("1K",)

        def generate(self, inputs):
            raise AssertionError("This request should not reach the adapter.")

    with TestClient(create_app(models={"example-model": OneKAdapter()})) as client:
        assert client.get("/api/v1/health").json()["model_image_sizes"] == {
            "example-model": ["1K"],
        }
        data = {"prompt": "Try on", "image_size": "2K"}
        response = client.post("/api/v1/try-ons", files=uploads(), data=data)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "unsupported_model_image_size"

        response = client.post(
            "/api/v1/try-ons", files=uploads(), data={**data, "validate_only": True}
        )
        assert response.json()["status"] == "validated"
