"""Local FLUX.2 [klein] 4B inference for the virtual try-on Studio."""

import base64
import io
from threading import Lock

from PIL import Image, ImageOps

from .try_on import GeneratedImage, TryOnInput, TryOnOutput

FLUX_MODEL_ID = "black-forest-labs/FLUX.2-klein-4B"


class FluxKlein:
    """Reuse a single GPU pipeline across requests."""

    image_sizes = ("1K",)

    def __init__(self) -> None:
        import torch
        from diffusers import Flux2KleinPipeline

        if not torch.cuda.is_available():
            raise RuntimeError("FLUX requires a GPU visible to CUDA or ROCm PyTorch.")
        self._torch = torch
        self._pipeline_class = Flux2KleinPipeline
        self._pipeline = None
        self._lock = Lock()

    def generate(self, inputs: TryOnInput) -> TryOnOutput:
        with Image.open(io.BytesIO(inputs.person.content)) as source:
            person = ImageOps.exif_transpose(source).convert("RGB")
        with Image.open(io.BytesIO(inputs.garment.content)) as source:
            garment = ImageOps.exif_transpose(source).convert("RGB")

        scale = 1024 / max(person.size)
        width, height = (max(64, round(side * scale / 16) * 16) for side in person.size)
        if self._torch.version.hip:
            # Keep two-reference attention within the memory budget of Radeon GPUs.
            for reference in (person, garment):
                reference.thumbnail((512, 512), Image.Resampling.LANCZOS)
        with self._lock, self._torch.inference_mode():
            if self._pipeline is None:
                pipeline = self._pipeline_class.from_pretrained(
                    FLUX_MODEL_ID, torch_dtype=self._torch.bfloat16
                )
                pipeline.enable_model_cpu_offload()
                self._pipeline = pipeline
            image = self._pipeline(
                image=[person, garment],
                prompt=inputs.prompt,
                width=width,
                height=height,
                num_inference_steps=4,
                guidance_scale=1.0,
                generator=self._torch.Generator("cuda").manual_seed(42),
            ).images[0]

        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        return TryOnOutput(
            images=[GeneratedImage(mime_type="image/png", data_url=f"data:image/png;base64,{encoded}")]
        )
