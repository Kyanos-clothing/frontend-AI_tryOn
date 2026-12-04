"""Inputs and outputs shared by the Studio and future try-on adapters."""

from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel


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


class GeneratedImage(BaseModel):
    mime_type: str
    data_url: str


class TryOnOutput(BaseModel):
    text: str = ""
    images: list[GeneratedImage]


class TryOnModel(Protocol):
    def generate(self, inputs: TryOnInput) -> TryOnOutput:
        """Return the generated images and any accompanying text."""
        ...
