"""Local web application for virtual try-on prompt experiments."""

from __future__ import annotations

import argparse
import io
import logging
import os
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, File, Form, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from .try_on import ImageInput, TryOnInput, TryOnModel, TryOnOutput, TryOnProviderError

ASSET_DIR = Path(__file__).with_name("web_assets")
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 32_000_000
MAX_PROMPT_CHARACTERS = 4_000
IMAGE_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
IMAGE_SIZES = ("1K", "2K", "4K")
logger = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class ImageSummary(BaseModel):
    filename: str
    width: int
    height: int
    mime_type: str


class TryOnResponse(BaseModel):
    id: str
    status: Literal["validated", "completed"]
    model: str | None
    elapsed_ms: int
    image_size: str
    inputs: dict[str, ImageSummary]
    output: TryOnOutput | None = None


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    models: list[str]
    image_sizes: tuple[str, ...] = IMAGE_SIZES
    model_image_sizes: dict[str, tuple[str, ...]]
    model_labels: dict[str, str]
    remote_models: list[str]
    max_image_mb: int = MAX_IMAGE_BYTES // (1024 * 1024)
    max_prompt_characters: int = MAX_PROMPT_CHARACTERS


def decode_image(content: bytes, mime_type: str, label: str) -> ImageInput:
    """Check that the file decodes and matches its declared format."""
    try:
        with Image.open(io.BytesIO(content), formats=list(IMAGE_FORMATS.values())) as image:
            if image.format != IMAGE_FORMATS[mime_type]:
                raise ApiError(415, "image_type_mismatch", f"The {label} image does not match its declared format.")
            width, height = image.size
            if width * height > MAX_IMAGE_PIXELS:
                raise ApiError(413, "image_dimensions_too_large", f"The {label} image exceeds 32 megapixels.")
            image.load()
    except Image.DecompressionBombError as exc:
        raise ApiError(413, "image_dimensions_too_large", f"The {label} image exceeds 32 megapixels.") from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise ApiError(422, "invalid_image", f"Could not read the {label} image.") from exc
    return ImageInput(content=content, mime_type=mime_type, width=width, height=height)


async def read_image_upload(upload: UploadFile, label: str) -> ImageInput:
    if not upload.filename:
        raise ApiError(400, "missing_image", f"Upload the {label} image.")
    mime_type = upload.content_type or ""
    if mime_type not in IMAGE_FORMATS:
        raise ApiError(415, "unsupported_image_type", f"The {label} image must be a JPEG, PNG, or WebP file.")
    content = await upload.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        raise ApiError(413, "image_too_large", f"The {label} image must be 10 MB or smaller.")
    if not content:
        raise ApiError(400, "empty_image", f"The {label} image file is empty.")
    return await run_in_threadpool(decode_image, content, mime_type, label)


def create_app(models: Mapping[str, TryOnModel] | None = None) -> FastAPI:
    """Create the Studio, optionally with a registry of try-on adapters."""
    registry = dict(models or {})
    model_image_sizes = {
        model_id: getattr(model, "image_sizes", IMAGE_SIZES)
        for model_id, model in registry.items()
    }
    studio = FastAPI(
        title="Kyanos Virtual Try-On Studio",
        description="A local playground for virtual try-on prompts and images.",
        version="0.1.0",
    )
    studio.mount("/assets", StaticFiles(directory=ASSET_DIR), name="assets")

    def error_response(error: ApiError) -> JSONResponse:
        request_id = str(uuid4())
        return JSONResponse(
            status_code=error.status_code,
            headers={"X-Request-ID": request_id},
            content={
                "id": request_id,
                "status": "failed",
                "error": {"code": error.code, "message": str(error)},
            },
        )

    @studio.exception_handler(ApiError)
    async def handle_api_error(_request, error: ApiError) -> JSONResponse:
        return error_response(error)

    @studio.exception_handler(RequestValidationError)
    async def handle_invalid_request(_request, error: RequestValidationError) -> JSONResponse:
        invalid_field = error.errors()[0]
        field = invalid_field["loc"][-1]
        if invalid_field["type"] == "missing" and field in ("person_image", "garment_image"):
            label = "person" if field == "person_image" else "garment"
            return error_response(ApiError(400, "missing_image", f"Upload the {label} image."))
        if field == "prompt":
            return error_response(ApiError(400, "invalid_prompt", "Enter a prompt of up to 4,000 characters."))
        return error_response(ApiError(422, "invalid_request", "Check the request format and fields."))

    @studio.get("/", include_in_schema=False)
    async def index():
        return FileResponse(ASSET_DIR / "index.html")

    @studio.get("/api/v1/health")
    async def health() -> HealthResponse:
        return HealthResponse(
            models=list(registry),
            model_image_sizes=model_image_sizes,
            model_labels={model_id: getattr(model, "label", model_id) for model_id, model in registry.items()},
            remote_models=[model_id for model_id, model in registry.items() if getattr(model, "is_remote", False)],
        )

    @studio.post("/api/v1/try-ons")
    async def create_try_on(
        response: Response,
        person_image: Annotated[UploadFile, File(description="Photo of the person")],
        garment_image: Annotated[UploadFile, File(description="Photo of the garment")],
        prompt: Annotated[str, Form(max_length=MAX_PROMPT_CHARACTERS)],
        image_size: Annotated[str, Form()] = "1K",
        model: Annotated[str | None, Form(max_length=100)] = None,
        validate_only: Annotated[bool, Form()] = False,
    ) -> TryOnResponse:
        started_at = time.perf_counter()
        if not prompt.strip():
            raise ApiError(400, "invalid_prompt", "Enter a prompt before running the test.")
        image_size = image_size.upper()
        if image_size not in IMAGE_SIZES:
            raise ApiError(400, "invalid_image_size", "Choose a resolution of 1K, 2K, or 4K.")

        model_id = (model or "").strip() or next(iter(registry), None)
        if not validate_only:
            if not registry:
                raise ApiError(503, "model_not_configured", "The Studio has no connected model.")
            if model_id not in registry:
                raise ApiError(400, "unknown_model", "The requested model is unavailable.")
            if image_size not in model_image_sizes[model_id]:
                supported = ", ".join(model_image_sizes[model_id])
                raise ApiError(400, "unsupported_model_image_size", f"This model supports: {supported}.")

        person = await read_image_upload(person_image, "person")
        garment = await read_image_upload(garment_image, "garment")
        output = None
        if not validate_only:
            try:
                inputs = TryOnInput(person=person, garment=garment, prompt=prompt, image_size=image_size)
                output = await run_in_threadpool(registry[model_id].generate, inputs)
            except TryOnProviderError as exc:
                raise ApiError(502, "model_error", str(exc)) from exc
            except Exception as exc:
                logger.exception("Try-on adapter failed")
                raise ApiError(502, "model_error", "The model could not complete the virtual try-on.") from exc

        request_id = str(uuid4())
        response.headers["X-Request-ID"] = request_id
        return TryOnResponse(
            id=request_id,
            status="validated" if validate_only else "completed",
            model=model_id,
            elapsed_ms=round((time.perf_counter() - started_at) * 1000),
            image_size=image_size,
            inputs={
                "person": image_summary(person_image, person),
                "garment": image_summary(garment_image, garment),
            },
            output=output,
        )

    return studio


def image_summary(upload: UploadFile, image: ImageInput) -> ImageSummary:
    return ImageSummary(
        filename=upload.filename,
        width=image.width,
        height=image.height,
        mime_type=image.mime_type,
    )


app = create_app()


def main(argv: list[str] | None = None) -> None:
    import uvicorn

    parser = argparse.ArgumentParser(description="Start Kyanos Virtual Try-On Studio.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--flux", action="store_true", help="Enable local FLUX.2 [klein] 4B inference.")
    parser.add_argument("--cloudflare", action="store_true", help="Enable FLUX.2 [klein] 4B on Workers AI.")
    args = parser.parse_args(argv)

    models: dict[str, TryOnModel] = {}
    if args.cloudflare:
        from .workers_ai import MODEL_ID, WorkersAIFlux

        try:
            models[MODEL_ID] = WorkersAIFlux(
                os.environ.get("CF_ACCOUNT_ID", "").strip(), os.environ.get("CF_API_TOKEN", "").strip()
            )
        except ValueError as exc:
            parser.error(str(exc))

    if args.flux:
        from .flux import FLUX_MODEL_ID, FluxKlein

        try:
            models[FLUX_MODEL_ID] = FluxKlein()
        except (ImportError, RuntimeError) as exc:
            parser.error(f"Could not initialize FLUX: {exc} Run 'make install-flux' with GPU PyTorch.")
    uvicorn.run(create_app(models) if models else app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
