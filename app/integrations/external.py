"""Embedding and vision integration adapters."""

import base64
from pathlib import Path

import httpx

from app.core.errors import EmbeddingError, VisionError


class OpenAICompatibleEmbeddings:
    def __init__(self, api_key: str, base_url: str, model: str, timeout_seconds: float = 60) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def embed(self, text: str) -> list[float]:
        try:
            response = httpx.post(
                f"{self.base_url}/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "input": text},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            return [float(value) for value in response.json()["data"][0]["embedding"]]
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as error:
            raise EmbeddingError("The embedding service failed.") from error


class OpenAICompatibleVision:
    def __init__(self, api_key: str, base_url: str, model: str, timeout_seconds: float = 60) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def describe_image(self, image_path: Path) -> str:
        try:
            encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
            suffix = image_path.suffix.lower().lstrip(".") or "jpeg"
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": [{"type": "text", "text": "Describe this activity photo briefly and factually. Do not infer people or events."}, {"type": "image_url", "image_url": {"url": f"data:image/{suffix};base64,{encoded}"}}]}],
                    "temperature": 0,
                },
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            return str(response.json()["choices"][0]["message"]["content"])
        except (httpx.HTTPError, KeyError, OSError, TypeError) as error:
            raise VisionError("The vision service failed.") from error
