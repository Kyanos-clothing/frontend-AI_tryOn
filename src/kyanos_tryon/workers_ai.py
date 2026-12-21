"""Use the Cloudflare-hosted FLUX.2 [klein] 4B model for prompt experiments."""

import base64
import io
import re

import httpx
from PIL import Image

from .try_on import (
    GeneratedImage,
    TryOnInput,
    TryOnOutput,
    TryOnProviderError,
    load_rgb,
)

MODEL_ID = "@cf/black-forest-labs/flux-2-klein-4b"
REFERENCE_EDGE = 480
OUTPUT_EDGE = 1024
OUTPUT_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


def encode_reference(image: Image.Image) -> bytes:
    image.thumbnail((REFERENCE_EDGE, REFERENCE_EDGE), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=94)
    return buffer.getvalue()


def generated_image(response: httpx.Response) -> GeneratedImage:
    try:
        payload = response.json()
        if payload["success"] is not True:
            raise TryOnProviderError("Cloudflare Workers AI could not generate the image.")
        encoded = payload["result"]["image"].split(",", 1)[-1]
        content = base64.b64decode(encoded, validate=True)
        with Image.open(io.BytesIO(content), formats=list(OUTPUT_FORMATS)) as image:
            mime_type = OUTPUT_FORMATS[image.format]
            image.verify()
    except (AttributeError, KeyError, TypeError, ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise TryOnProviderError("Cloudflare Workers AI returned an invalid image response.") from exc
    return GeneratedImage(mime_type=mime_type, data_url=f"data:{mime_type};base64,{encoded}")


class WorkersAIFlux:
    label = "FLUX.2 [klein] 4B (Cloudflare)"
    image_sizes = ("1K",)
    is_remote = True

    def __init__(self, account_id: str, api_token: str) -> None:
        if not re.fullmatch(r"[a-fA-F0-9]{32}", account_id):
            raise ValueError("Set CF_ACCOUNT_ID to the 32-character Cloudflare Account ID.")
        if not api_token:
            raise ValueError("Set CF_API_TOKEN to your Cloudflare Workers AI token.")
        self._url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{MODEL_ID}"
        self._token = api_token

    def generate(self, inputs: TryOnInput) -> TryOnOutput:
        references = [load_rgb(image) for image in inputs.references]
        person = references[0]
        scale = OUTPUT_EDGE / max(person.size)
        width, height = (max(256, round(side * scale / 32) * 32) for side in person.size)
        names = ["person.jpg", "garment.jpg", *(f"garment-reference-{n}.jpg" for n in range(1, len(references) - 1))]
        try:
            response = httpx.post(
                self._url,
                headers={"Authorization": f"Bearer {self._token}"},
                files={
                    f"input_image_{index}": (name, encode_reference(image), "image/jpeg")
                    for index, (name, image) in enumerate(zip(names, references))
                },
                data={
                    "prompt": inputs.prompt,
                    "width": str(width),
                    "height": str(height),
                    "seed": "42",
                },
                timeout=httpx.Timeout(90, connect=10),
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise TryOnProviderError("Cloudflare Workers AI took too long to respond.") from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            message = {
                401: "Check CF_ACCOUNT_ID and the Workers AI API token.",
                403: "Check that the Workers AI API token has access to this account.",
                429: "Cloudflare Workers AI reached its request or usage limit. Try again later.",
            }.get(status, f"Cloudflare Workers AI returned HTTP {status}.")
            raise TryOnProviderError(message) from exc
        except httpx.RequestError as exc:
            raise TryOnProviderError("The Studio could not reach Cloudflare Workers AI.") from exc
        return TryOnOutput(images=[generated_image(response)])
