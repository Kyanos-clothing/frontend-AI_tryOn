"""Inputs and outputs shared by the Studio and its try-on adapters."""

import io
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
