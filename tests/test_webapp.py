import base64
from io import BytesIO

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from PIL import Image

from kyanos_tryon.flux import FLUX_MODEL_ID, FluxKlein
from kyanos_tryon.prompt_pr import REPOSITORY
from kyanos_tryon.try_on import TryOnOutput
from kyanos_tryon.webapp import MAX_IMAGE_BYTES, create_app, main
from kyanos_tryon.workers_ai import MODEL_ID, WorkersAIFlux


def image_bytes(image_format="PNG", size=(13, 17), color="#006f5a"):
    buffer = BytesIO()
    Image.new("RGB", size, color).save(buffer, format=image_format)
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
    prompt = "  " + "Keep the shoes unchanged.\n" * 200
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


def test_omitting_the_prompt_uses_the_versioned_default():
    class TestAdapter:
        def generate(self, inputs):
            return TryOnOutput(text=inputs.prompt, images=[])

    with TestClient(create_app(models={"example-model": TestAdapter()})) as client:
        default = client.get("/api/v1/health").json()["default_prompt"]
        response = client.post("/api/v1/try-ons", files=uploads())
        assert response.status_code == 200
        assert response.json()["output"]["text"] == default
        response = client.post("/api/v1/try-ons", files=uploads(), data={"prompt": ""})
        assert response.status_code == 400


def test_prompt_pr_is_limited_to_the_local_studio_and_keeps_the_exact_prompt():
    submitted = []

    def propose(prompt):
        submitted.append(prompt)
        return 42

    url = "http://127.0.0.1:7860"
    path = "/api/v1/prompt/pull-requests"
    prompt = "  " + "Keep the original shoes.\n" * 200
    with TestClient(create_app(propose_prompt=propose), base_url=url, client=("127.0.0.1", 12345)) as client:
        assert client.get("/api/v1/health").json()["prompt_pr_enabled"]
        for headers in [{}, {"origin": "https://example.com"}, {"origin": url, "host": "example.com"}]:
            response = client.post(path, headers=headers, json={"prompt": prompt})
            assert response.status_code == 403
        response = client.post(path, headers={"origin": url}, json={"prompt": " "})
        assert response.status_code == 400
        assert not submitted
        response = client.post(path, headers={"origin": url}, json={"prompt": prompt})

    assert response.status_code == 200
    assert response.json() == {"number": 42, "url": f"https://github.com/{REPOSITORY}/pull/42"}
    assert submitted == [prompt]


def test_workers_ai_receives_the_exact_prompt_and_ordered_references(monkeypatch):
    account_id = "a" * 32
    prompt = "  Dress image 0 in the shirt from image 1.\n"
    encoded = base64.b64encode(image_bytes("JPEG")).decode("ascii")
    files = [
        ("person_image", ("person.jpg", image_bytes("JPEG", (832, 1248)), "image/jpeg")),
        ("garment_image", ("garment.png", image_bytes(size=(650, 650)), "image/png")),
        ("garment_references", ("side.png", image_bytes(size=(480, 320)), "image/png")),
        ("garment_references", ("back.png", image_bytes(size=(240, 480)), "image/png")),
    ]

    def post(url, *, headers, files, data, timeout):
        assert url == f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{MODEL_ID}"
        assert headers == {"Authorization": "Bearer test-token"}
        assert data == {"prompt": prompt, "width": "672", "height": "1024", "seed": "42"}
        assert list(files) == ["input_image_0", "input_image_1", "input_image_2", "input_image_3"]
        assert files["input_image_0"][0] == "person.jpg"
        assert files["input_image_1"][0] == "garment.jpg"
        for index, size in enumerate([(320, 480), (480, 480), (480, 320), (240, 480)]):
            field = f"input_image_{index}"
            _, reference, media_type = files[field]
            assert media_type == "image/jpeg"
            with Image.open(BytesIO(reference)) as image:
                assert image.format == "JPEG"
                assert image.size == size
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "success": True, "result": {"image": encoded},
        })

    monkeypatch.setattr(httpx, "post", post)
    with TestClient(create_app(models={MODEL_ID: WorkersAIFlux(account_id, "test-token")})) as client:
        health = client.get("/api/v1/health").json()
        assert health["remote_models"] == [MODEL_ID]
        assert health["model_labels"][MODEL_ID] == "FLUX.2 [klein] 4B (Cloudflare)"
        response = client.post("/api/v1/try-ons", files=files, data={"prompt": prompt, "model": MODEL_ID})
        oversized = client.post(
            "/api/v1/try-ons", files=[*files, files[-1]], data={"prompt": prompt, "model": MODEL_ID}
        )

    assert response.status_code == 200
    result = response.json()
    assert result["model"] == MODEL_ID
    assert result["inputs"]["garment_reference_1"]["filename"] == "side.png"
    assert result["inputs"]["garment_reference_2"]["filename"] == "back.png"
    assert result["output"]["images"] == [{"mime_type": "image/jpeg", "data_url": f"data:image/jpeg;base64,{encoded}"}]
    assert oversized.status_code == 400
    assert oversized.json()["error"]["code"] == "too_many_references"


def test_workers_ai_errors_do_not_expose_the_upstream_body(monkeypatch):
    def post(url, **kwargs):
        return httpx.Response(401, request=httpx.Request("POST", url), text="upstream error details")

    monkeypatch.setattr(httpx, "post", post)
    with TestClient(create_app(models={MODEL_ID: WorkersAIFlux("a" * 32, "test-token")})) as client:
        response = client.post("/api/v1/try-ons", files=uploads(), data={"prompt": "Try on"})

    assert response.status_code == 502
    assert response.json()["error"] == {
        "code": "model_error",
        "message": "Check CF_ACCOUNT_ID and the Workers AI API token.",
    }


def test_combines_all_garment_views_and_sends_product_json():
    received = []

    class TestAdapter:
        def generate(self, inputs):
            received.append(inputs)
            return TryOnOutput(images=[])

    files = uploads()
    files["garment_image"] = ("front.png", image_bytes(color="#ff0000"), "image/png")
    references = [
        ("garment_references", (f"angle-{index}.png", image_bytes(color=color), "image/png"))
        for index, color in enumerate(["#0000ff", "#00ff00", "#ffff00", "#00ffff"], start=1)
    ]
    context = '{"title":"Stone dress","productType":"Dresses"}'
    with TestClient(create_app(models={"example": TestAdapter()})) as client:
        result = client.post(
            "/api/v1/try-ons",
            files=[*files.items(), *references],
            data={"prompt": "Edit image 0.", "combine_garment_views": True, "product_context": context},
        )
        invalid = client.post("/api/v1/try-ons", files=files, data={"product_context": "[]"})

    assert result.status_code == 200
    data = result.json()
    assert data["inputs"]["garment_reference_4"]["filename"] == "angle-4.png"
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "invalid_product_context"
    inputs = received[0]
    assert inputs.prompt.startswith("Edit image 0.\n\nShopify product facts")
    assert inputs.prompt.endswith('{"title": "Stone dress", "productType": "Dresses"}')
    assert len(inputs.references) == 2
    assert inputs.person.content == files["person_image"][1]
    assert data["garment_sheet"] == f"data:image/png;base64,{base64.b64encode(inputs.garment.content).decode()}"
    with Image.open(BytesIO(inputs.garment.content)) as sheet:
        assert sheet.size == (480, 480)
        colors = {color for _, color in sheet.getcolors()}
        assert {(255, 0, 0), (0, 0, 255), (0, 255, 0), (255, 255, 0), (0, 255, 255)} <= colors


@pytest.mark.parametrize("has_cloudflare, has_gpu", [(True, True), (True, False), (False, True), (False, False)])
def test_auto_start_loads_env_file_and_detects_models(monkeypatch, tmp_path, has_cloudflare, has_gpu):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CF_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CF_API_TOKEN", raising=False)
    if has_cloudflare:
        (tmp_path / ".env").write_text(f"CF_ACCOUNT_ID={'a' * 32}\nCF_API_TOKEN=file-token\n", encoding="utf-8-sig")
        monkeypatch.setenv("CF_ACCOUNT_ID", "b" * 32)

    def init_gpu(self):
        if not has_gpu:
            raise RuntimeError("GPU not available")

    cloud_init = WorkersAIFlux.__init__

    def init_cloudflare(self, account_id, token):
        if has_cloudflare:
            assert account_id == "b" * 32
            assert token == "file-token"
        cloud_init(self, account_id, token)

    def check_health(studio, **kwargs):
        with TestClient(studio) as client:
            health = client.get("/api/v1/health").json()
        providers = {MODEL_ID: has_cloudflare, FLUX_MODEL_ID: has_gpu}
        assert health["models"] == [model for model, available in providers.items() if available]
        assert set(health["unavailable_models"]) == {model for model, available in providers.items() if not available}
        assert "file-token" not in str(health)

    monkeypatch.setattr(FluxKlein, "__init__", init_gpu)
    monkeypatch.setattr(WorkersAIFlux, "__init__", init_cloudflare)
    monkeypatch.setattr(uvicorn, "run", check_health)
    main(["--auto"])
