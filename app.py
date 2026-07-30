import base64
import os
from uuid import uuid4

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from google import genai


load_dotenv()

app = Flask(__name__, static_folder="static", static_url_path="")
ALLOWED_IMAGE_SIZES = {"1K", "2K", "4K"}
MODEL_NAME = "models/gemini-3.1-flash-lite-image"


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


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/api/v1/health")
def health():
    return jsonify(
        {
            "status": "ok",
            "model": MODEL_NAME,
            "gemini_configured": bool(os.environ.get("GEMINI_API_KEY")),
        }
    )


@app.post("/api/v1/generations")
@app.post("/api/generate")
def generate():
    request_id = str(uuid4())
    payload = request.get_json(silent=True) or {}
    prompt = str(payload.get("prompt", "")).strip()

    if not prompt:
        return api_error(
            "invalid_prompt",
            "Enter a prompt to generate an image.",
            400,
            request_id,
        )

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return api_error(
            "service_not_configured",
            "GEMINI_API_KEY is not configured on the server.",
            503,
            request_id,
        )

    try:
        temperature = min(2, max(0, float(payload.get("temperature", 1))))
    except (TypeError, ValueError):
        return api_error(
            "invalid_temperature",
            "Temperature must be a number between 0 and 2.",
            400,
            request_id,
        )

    image_size = str(payload.get("image_size", payload.get("imageSize", "1K"))).upper()
    if image_size not in ALLOWED_IMAGE_SIZES:
        return api_error(
            "invalid_image_size",
            "Image size must be 1K, 2K, or 4K.",
            400,
            request_id,
        )

    generation_config = {
        "temperature": temperature,
        "max_output_tokens": 65536,
        "top_p": 0.95,
        "thinking_level": "minimal",
        "image_config": {
            "image_size": image_size,
        },
    }

    try:
        client = genai.Client(api_key=api_key)
        interaction = client.interactions.create(
            model=MODEL_NAME,
            input=prompt,
            generation_config=generation_config,
            response_modalities=["image", "text"],
        )

        text_parts = []
        images = []
        for step in interaction.steps:
            if step.type != "model_output" or not step.content:
                continue
            for part in step.content:
                if part.type == "text":
                    text_parts.append(part.text)
                elif part.type == "image":
                    raw_image = base64.b64decode(part.data)
                    image_data = base64.b64encode(raw_image).decode("ascii")
                    images.append(
                        {
                            "mime_type": "image/png",
                            "data_url": f"data:image/png;base64,{image_data}",
                        }
                    )

        response = jsonify(
            {
                "id": request_id,
                "status": "completed",
                "model": MODEL_NAME,
                "output": {"text": "\n".join(text_parts), "images": images},
            }
        )
        response.headers["X-Request-ID"] = request_id
        return response
    except Exception:
        app.logger.exception("Gemini generation failed")
        return api_error(
            "upstream_error",
            "Gemini could not complete the generation request.",
            502,
            request_id,
        )


if __name__ == "__main__":
    app.run(debug=True, port=5000)