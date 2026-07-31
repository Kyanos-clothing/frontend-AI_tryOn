import base64
import os
from uuid import uuid4

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from google import genai


load_dotenv()

app = Flask(__name__, static_folder="static", static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024
ALLOWED_IMAGE_SIZES = {"1K", "2K", "4K"}
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MODEL_NAME = "models/gemini-3.1-flash-lite-image"
TRY_ON_MODEL_NAME = "models/gemini-3.1-flash-image"


def api_error(code, message, status_code, request_id):
    response = jsonify(
        {
            "id": request_id,
            "status": "failed",
            "error": {"code": code, "message": message},
        }
    )
    response.status_code = status_code
    response.headers["X-Request-ID"] = request_id
    return response


def interaction_output(interaction):
    text_parts = []
    images = []
    for step in interaction.steps:
        if step.type != "model_output" or not step.content:
            continue
        for part in step.content:
            if part.type == "text":
                text_parts.append(part.text)
            elif part.type == "image":
                image_data = base64.b64encode(base64.b64decode(part.data)).decode("ascii")
                images.append(
                    {
                        "mime_type": "image/png",
                        "data_url": f"data:image/png;base64,{image_data}",
                    }
                )
    return {"text": "\n".join(text_parts), "images": images}


def read_image_upload(field_name, request_id):
    uploaded_file = request.files.get(field_name)
    if not uploaded_file or not uploaded_file.filename:
        return None, api_error(
            "missing_image",
            f"The {field_name} file is required.",
            400,
            request_id,
        )
    if uploaded_file.mimetype not in ALLOWED_IMAGE_TYPES:
        return None, api_error(
            "unsupported_image_type",
            f"The {field_name} file must be JPEG, PNG, or WebP.",
            415,
            request_id,
        )

    image_bytes = uploaded_file.read(MAX_IMAGE_BYTES + 1)
    if len(image_bytes) > MAX_IMAGE_BYTES:
        return None, api_error(
            "image_too_large",
            f"The {field_name} file must be 10 MB or smaller.",
            413,
            request_id,
        )
    if not image_bytes:
        return None, api_error(
            "empty_image",
            f"The {field_name} file is empty.",
            400,
            request_id,
        )
    return {"bytes": image_bytes, "mime_type": uploaded_file.mimetype}, None


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/api/v1/health")
def health():
    return jsonify(
        {
            "status": "ok",
            "model": MODEL_NAME,
            "try_on_model": TRY_ON_MODEL_NAME,
            "gemini_configured": bool(os.environ.get("GEMINI_API_KEY")),
        }
    )


@app.post("/api/v1/try-ons")
def create_try_on():
    request_id = str(uuid4())
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return api_error(
            "service_not_configured",
            "GEMINI_API_KEY is not configured on the server.",
            503,
            request_id,
        )

    person_image, error = read_image_upload("person_image", request_id)
    if error:
        return error
    garment_image, error = read_image_upload("garment_image", request_id)
    if error:
        return error

    image_size = request.form.get("image_size", "1K").upper()
    if image_size not in ALLOWED_IMAGE_SIZES:
        return api_error(
            "invalid_image_size",
            "Image size must be 1K, 2K, or 4K.",
            400,
            request_id,
        )

    prompt = request.form.get("prompt", "").strip()
    if not prompt:
        return api_error(
            "invalid_prompt",
            "The prompt field is required.",
            400,
            request_id,
        )
    if len(prompt) > 4000:
        return api_error(
            "prompt_too_long",
            "Prompt must be 4000 characters or fewer.",
            400,
            request_id,
        )

    interaction_input = [
        {"type": "text", "text": prompt},
        {
            "type": "image",
            "data": base64.b64encode(person_image["bytes"]).decode("ascii"),
            "mime_type": person_image["mime_type"],
        },
        {
            "type": "image",
            "data": base64.b64encode(garment_image["bytes"]).decode("ascii"),
            "mime_type": garment_image["mime_type"],
        },
    ]

    try:
        client = genai.Client(api_key=api_key)
        interaction = client.interactions.create(
            model=TRY_ON_MODEL_NAME,
            input=interaction_input,
            generation_config={"temperature": 0.7, "thinking_level": "minimal"},
            response_format=[
                {"type": "text"},
                {"type": "image", "image_size": image_size},
            ],
        )
        response = jsonify(
            {
                "id": request_id,
                "status": "completed",
                "model": TRY_ON_MODEL_NAME,
                "output": interaction_output(interaction),
            }
        )
        response.headers["X-Request-ID"] = request_id
        return response
    except Exception:
        app.logger.exception("Gemini virtual try-on failed")
        return api_error(
            "upstream_error",
            "Gemini could not complete the virtual try-on request.",
            502,
            request_id,
        )

if __name__ == "__main__":
    app.run(debug=True, port=5000)