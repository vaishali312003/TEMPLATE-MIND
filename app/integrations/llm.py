"""OpenAI-compatible structured LLM integration."""

from typing import TypeVar

import httpx
from pydantic import BaseModel

from app.core.errors import LLMOutputValidationError

Model = TypeVar("Model", bound=BaseModel)


class OpenAICompatibleLLM:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        timeout_seconds: float,
        max_retries: int,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    def structured_output(self, prompt: str, response_model: type[Model]) -> Model:
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": response_model.__name__,
                    "schema": response_model.model_json_schema(),
                    "strict": True,
                },
            },
            "temperature": 0,
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

        last_error: Exception | None = None
        for _ in range(self.max_retries + 1):
            try:
                response = httpx.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=self.timeout_seconds,
                )
                response.raise_for_status()
                data = response.json()
                content = data["choices"][0]["message"]["content"]
                return response_model.model_validate_json(content)
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as error:
                last_error = error
        raise LLMOutputValidationError("The LLM response could not be validated.") from last_error
