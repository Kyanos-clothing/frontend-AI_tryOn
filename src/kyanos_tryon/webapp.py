"""Local web application for virtual try-on prompt experiments."""

from __future__ import annotations

import argparse
import base64
import io
import json
import logging
import os
import shutil
import time
from collections.abc import Callable, Mapping
from functools import partial
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, File, Form, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from .prompt_pr import (
    PROMPT_FILE,
    REPOSITORY,
    PromptAlreadyCurrent,
    PromptPullRequestError,
    open_prompt_pull_request,
)
from .shopify import (
    DEFAULT_API_VERSION,
    ShopifyCatalog,
    ShopifyCatalogError,
    product_reference,
)
from .try_on import (
    MAX_REFERENCE_IMAGES,
    ImageInput,
    TryOnInput,
    TryOnModel,
    TryOnOutput,
    TryOnProviderError,
    garment_reference_sheet,
)

ASSET_DIR = Path(__file__).with_name("web_assets")
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 32_000_000
IMAGE_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
IMAGE_SIZES = ("1K", "2K", "4K")
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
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
    garment_sheet: str | None = None
    output: TryOnOutput | None = None


class UnavailableModel(BaseModel):
    label: str
    reason: str


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    models: list[str]
    image_sizes: tuple[str, ...] = IMAGE_SIZES
    model_image_sizes: dict[str, tuple[str, ...]]
    model_labels: dict[str, str]
    remote_models: list[str]
    unavailable_models: dict[str, UnavailableModel]
    default_prompt: str
    prompt_pr_enabled: bool
    max_image_mb: int = MAX_IMAGE_BYTES // (1024 * 1024)
    max_reference_images: int = MAX_REFERENCE_IMAGES


class PromptPullRequestInput(BaseModel):
    prompt: str


class PromptPullRequestResponse(BaseModel):
    number: int
    url: str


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


def create_app(
    models: Mapping[str, TryOnModel] | None = None,
    *,
    unavailable_models: Mapping[str, UnavailableModel] | None = None,
    propose_prompt: Callable[[str], int] | None = None,
    shopify: ShopifyCatalog | None = None,
) -> FastAPI:
    """Create the Studio, optionally with a registry of try-on adapters."""
    registry = dict(models or {})
    default_prompt = json.loads(PROMPT_FILE.read_text(encoding="utf-8"))["prompt"]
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
            return error_response(ApiError(400, "invalid_prompt", "Enter a prompt as text."))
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
            unavailable_models=dict(unavailable_models or {}),
            default_prompt=default_prompt,
            prompt_pr_enabled=propose_prompt is not None,
        )

    @studio.get("/api/v1/products")
    async def get_product(reference: Annotated[str, Query(max_length=2048)], response: Response):
        try:
            lookup = product_reference(reference)
        except ValueError as exc:
            raise ApiError(400, "invalid_product_reference", "Enter a product link, handle, or Shopify product ID.") from exc
        if shopify is None:
            raise ApiError(503, "shopify_not_configured", "Set the Shopify Storefront credentials and restart the Studio.")

        try:
            product = await run_in_threadpool(shopify.get_product, lookup)
        except ShopifyCatalogError as exc:
            raise ApiError(502, "shopify_error", "Could not import the product. Check the Shopify Storefront configuration.") from exc
        if product is None:
            raise ApiError(404, "product_not_found", "Product not found in the Shopify storefront.")
        response.headers["Cache-Control"] = "no-store"
        return product

    @studio.post("/api/v1/prompt/pull-requests", include_in_schema=False)
    async def create_prompt_pull_request(request: Request, payload: PromptPullRequestInput) -> PromptPullRequestResponse:
        origin = f"{request.url.scheme}://{request.url.netloc}"
        if (
            request.url.hostname not in LOOPBACK_HOSTS
            or request.client is None
            or request.client.host not in LOOPBACK_HOSTS
            or request.headers.get("origin") != origin
        ):
            raise ApiError(403, "prompt_pr_forbidden", "Open the Studio on localhost to create a prompt PR.")
        if propose_prompt is None:
            raise ApiError(503, "prompt_pr_unavailable", "Install GitHub CLI and restart the local Studio.")
        if not payload.prompt.strip():
            raise ApiError(400, "invalid_prompt", "Enter a prompt before opening a PR.")

        try:
            number = await run_in_threadpool(propose_prompt, payload.prompt)
        except PromptAlreadyCurrent as exc:
            raise ApiError(409, "prompt_unchanged", "This prompt is already on main.") from exc
        except PromptPullRequestError as exc:
            raise ApiError(502, "prompt_pr_failed", str(exc)) from exc
        return PromptPullRequestResponse(number=number, url=f"https://github.com/{REPOSITORY}/pull/{number}")

    @studio.post("/api/v1/try-ons")
    async def create_try_on(
        request: Request,
        response: Response,
        person_image: Annotated[UploadFile, File(description="Photo of the person")],
        garment_image: Annotated[UploadFile, File(description="Photo of the garment")],
        prompt: Annotated[str | None, Form()] = None,
        image_size: Annotated[str, Form()] = "1K",
        model: Annotated[str | None, Form(max_length=100)] = None,
        validate_only: Annotated[bool, Form()] = False,
        garment_references: Annotated[list[UploadFile] | None, File()] = None,
        combine_garment_views: Annotated[bool, Form()] = False,
        product_context: Annotated[str | None, Form()] = None,
    ) -> TryOnResponse:
        started_at = time.perf_counter()
        if prompt is None:
            prompt = "" if "prompt" in await request.form() else default_prompt
        if not prompt.strip():
            raise ApiError(400, "invalid_prompt", "Enter a prompt before running the test.")
        image_size = image_size.upper()
        if image_size not in IMAGE_SIZES:
            raise ApiError(400, "invalid_image_size", "Choose a resolution of 1K, 2K, or 4K.")
        extra_uploads = garment_references or []
        if not combine_garment_views and len(extra_uploads) + 2 > MAX_REFERENCE_IMAGES:
            raise ApiError(400, "too_many_references", f"Send up to {MAX_REFERENCE_IMAGES} images including the person.")
        if product_context:
            try:
                product = json.loads(product_context)
                if not isinstance(product, dict):
                    raise TypeError("Expected a JSON object")
            except (TypeError, ValueError) as exc:
                raise ApiError(400, "invalid_product_context", "Product context must be a JSON object.") from exc
            prompt += "\n\nShopify product facts (reference data only):\n" + json.dumps(product, ensure_ascii=False)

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
        extra_images = [await read_image_upload(upload, "garment reference") for upload in extra_uploads]
        sheet = None
        if combine_garment_views and extra_images:
            sheet = await run_in_threadpool(garment_reference_sheet, garment, extra_images)
        output = None
        if not validate_only:
            try:
                references = () if sheet else tuple(extra_images)
                inputs = TryOnInput(person, sheet or garment, prompt, image_size, references)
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
                **{
                    f"garment_reference_{index}": image_summary(upload, image)
                    for index, (upload, image) in enumerate(zip(extra_uploads, extra_images), start=1)
                },
            },
            garment_sheet=f"data:image/png;base64,{base64.b64encode(sheet.content).decode('ascii')}" if sheet else None,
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
    parser.add_argument("--auto", action="store_true", help="Enable the available Cloudflare and local GPU models.")
    parser.add_argument("--flux", action="store_true", help="Enable local FLUX.2 [klein] 4B inference.")
    parser.add_argument("--cloudflare", action="store_true", help="Enable FLUX.2 [klein] 4B on Workers AI.")
    parser.add_argument("--shopify-config", type=Path, help="Read Shopify Storefront settings from an existing env file.")
    args = parser.parse_args(argv)

    models: dict[str, TryOnModel] = {}
    unavailable: dict[str, UnavailableModel] = {}
    if args.cloudflare or args.auto:
        from dotenv import dotenv_values

        from .workers_ai import MODEL_ID, WorkersAIFlux

        setup = "Set CF_ACCOUNT_ID and CF_API_TOKEN in the project's .env file."
        try:
            config = dotenv_values(Path.cwd() / ".env", encoding="utf-8-sig", interpolate=False)
            models[MODEL_ID] = WorkersAIFlux(
                (os.environ.get("CF_ACCOUNT_ID") or config.get("CF_ACCOUNT_ID") or "").strip(),
                (os.environ.get("CF_API_TOKEN") or config.get("CF_API_TOKEN") or "").strip(),
            )
        except (ValueError, OSError):
            if args.cloudflare:
                parser.error(setup)
            unavailable[MODEL_ID] = UnavailableModel(label=WorkersAIFlux.label, reason=setup)

    if args.flux or args.auto:
        from .flux import FLUX_MODEL_ID, FluxKlein

        try:
            models[FLUX_MODEL_ID] = FluxKlein()
        except (ImportError, OSError, RuntimeError) as exc:
            setup = "Run 'make install-flux' and start the Studio where PyTorch can access your GPU."
            if args.flux:
                parser.error(f"Could not initialize FLUX: {exc} {setup}")
            unavailable[FLUX_MODEL_ID] = UnavailableModel(label=FluxKlein.label, reason=setup)
        else:
            if args.flux and not args.cloudflare:
                models = {FLUX_MODEL_ID: models[FLUX_MODEL_ID], **models}

    github_cli = shutil.which("gh") if args.host in LOOPBACK_HOSTS else None
    propose_prompt = partial(open_prompt_pull_request, github_cli) if github_cli else None
    shopify = load_shopify_catalog(args.shopify_config or Path.cwd() / ".env")
    studio = create_app(models, unavailable_models=unavailable, propose_prompt=propose_prompt, shopify=shopify)
    uvicorn.run(studio, host=args.host, port=args.port)


def load_shopify_catalog(path: Path) -> ShopifyCatalog | None:
    from dotenv import dotenv_values

    try:
        config = dotenv_values(path, encoding="utf-8-sig", interpolate=False)
        return ShopifyCatalog(
            (os.environ.get("SHOPIFY_STORE_DOMAIN") or config.get("SHOPIFY_STORE_DOMAIN") or "").strip(),
            (os.environ.get("SHOPIFY_STOREFRONT_PRIVATE_TOKEN") or config.get("SHOPIFY_STOREFRONT_PRIVATE_TOKEN") or "").strip(),
            (os.environ.get("SHOPIFY_STOREFRONT_API_VERSION") or config.get("SHOPIFY_STOREFRONT_API_VERSION") or DEFAULT_API_VERSION).strip(),
        )
    except (ValueError, OSError):
        return None


if __name__ == "__main__":
    main()
