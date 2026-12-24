"""Inputs and outputs shared by the Studio and its try-on adapters."""

import io
import math
from dataclasses import dataclass
from typing import Protocol

from PIL import Image, ImageOps
from pydantic import BaseModel

MAX_REFERENCE_IMAGES = 4


@dataclass(frozen=True)
class ImageInput:
    content: bytes
    mime_type: str
    width: int
    height: int


@dataclass(frozen=True)
class TryOnInput:
    person: ImageInput
    garment: ImageInput
    prompt: str
    image_size: str
    garment_references: tuple[ImageInput, ...] = ()

    @property
    def references(self) -> tuple[ImageInput, ...]:
        return (self.person, self.garment, *self.garment_references)


class GeneratedImage(BaseModel):
    mime_type: str
    data_url: str


class TryOnOutput(BaseModel):
    text: str = ""
    images: list[GeneratedImage]


class TryOnProviderError(RuntimeError):
    """A provider error with a message that is safe to show in the Studio."""


class TryOnModel(Protocol):
    def generate(self, inputs: TryOnInput) -> TryOnOutput:
        """Return the generated images and any accompanying text."""
        ...


def load_rgb(image: ImageInput) -> Image.Image:
    """Read an upload in its displayed orientation."""
    with Image.open(io.BytesIO(image.content)) as source:
        return ImageOps.exif_transpose(source).convert("RGB")


def garment_reference_sheet(garment: ImageInput, extras: list[ImageInput]) -> ImageInput:
    """Keep the main garment prominent while showing all selected angles in one image."""
    if not extras:
        return garment

    edge = 480
    primary_width = 332
    gap = 4
    sheet = Image.new("RGB", (edge, edge), "#f5f5f5")

    def place(source: ImageInput, left: int, top: int, width: int, height: int) -> None:
        fitted = ImageOps.contain(load_rgb(source), (width, height), Image.Resampling.LANCZOS)
        sheet.paste(fitted, (left + (width - fitted.width) // 2, top + (height - fitted.height) // 2))

    place(garment, 0, 0, primary_width, edge)
    side_width = edge - primary_width - gap
    columns = math.ceil(math.sqrt(len(extras) * side_width / edge))
    rows = math.ceil(len(extras) / columns)
    tile_width = (side_width - gap * (columns - 1)) // columns
    tile_height = (edge - gap * (rows - 1)) // rows
    for index, image in enumerate(extras):
        row, column = divmod(index, columns)
        left = primary_width + gap + column * (tile_width + gap)
        place(image, left, row * (tile_height + gap), tile_width, tile_height)

    output = io.BytesIO()
    sheet.save(output, format="PNG")
    return ImageInput(output.getvalue(), "image/png", edge, edge)
