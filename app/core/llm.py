import json
import os
import time
from threading import Lock
from typing import Optional, Type, TypeVar, Union
from urllib.request import Request, urlopen

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel


load_dotenv()

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MODELS_CACHE_SECONDS = 300

api_key = os.environ.get("OPENROUTER_API_KEY")
client = OpenAI(base_url=OPENROUTER_BASE_URL, api_key=api_key)

T = TypeVar("T", bound=BaseModel)

_models_cache: tuple[float, list[dict]] = (0, [])
_models_lock = Lock()


def _fetch_free_models() -> list[dict]:
    """Return every currently listed free text-generation model."""
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    request = Request(f"{OPENROUTER_BASE_URL}/models", headers=headers)
    with urlopen(request, timeout=15) as response:
        payload = json.load(response)

    models = []
    for model in payload.get("data", []):
        model_id = model.get("id", "")
        output_modalities = model.get("architecture", {}).get("output_modalities", [])
        pricing = model.get("pricing", {})
        is_free = (
            model_id.endswith(":free")
            and str(pricing.get("prompt", "")) == "0"
            and str(pricing.get("completion", "")) == "0"
        )
        if is_free and "text" in output_modalities:
            models.append(model)

    if not models:
        raise RuntimeError("OpenRouter returned no free text-generation models.")
    return models


def get_free_models(force_refresh: bool = False) -> list[dict]:
    """Get the live free-model catalog, cached briefly to avoid repeated lookups."""
    global _models_cache
    with _models_lock:
        fetched_at, models = _models_cache
        if force_refresh or not models or time.monotonic() - fetched_at >= MODELS_CACHE_SECONDS:
            models = _fetch_free_models()
            _models_cache = (time.monotonic(), models)
        return list(models)


def _ordered_model_ids(response_format: Optional[Type[BaseModel]]) -> list[str]:
    models = get_free_models()
    if response_format:
        # Try models advertising structured-output support first, while retaining
        # every other free text model as a fallback.
        models.sort(
            key=lambda model: "response_format" not in model.get("supported_parameters", [])
        )
    return [model["id"] for model in models]


def generate_chat_completion(
    messages: list[dict],
    temperature: float = 0.2,
    response_format: Optional[Type[T]] = None,
    max_retries: Optional[int] = None,
) -> Union[str, T]:
    """Try each live OpenRouter free model until one completes the request.

    ``max_retries`` is retained for callers that want an explicit cap. By
    default there is no cap, so the entire current free-model catalog is tried.
    """
    model_ids = _ordered_model_ids(response_format)
    if max_retries is not None:
        model_ids = model_ids[: max_retries + 1]

    errors: list[str] = []
    for attempt, model_id in enumerate(model_ids, start=1):
        print(f"Routing request to: {model_id} ({attempt}/{len(model_ids)})")
        try:
            if response_format:
                response = client.beta.chat.completions.parse(
                    model=model_id,
                    messages=messages,
                    temperature=temperature,
                    response_format=response_format,
                    extra_headers={"HTTP-Referer": "http://localhost:8000"},
                )
                return response.choices[0].message.parsed

            response = client.chat.completions.create(
                model=model_id,
                messages=messages,
                temperature=temperature,
                extra_headers={"HTTP-Referer": "http://localhost:8000"},
            )
            return response.choices[0].message.content
        except Exception as exc:
            print(f"Error with {model_id}: {exc}")
            errors.append(f"{model_id}: {exc}")
            if attempt < len(model_ids):
                print(f"Trying next free model... ({len(model_ids) - attempt} remaining)")

    summary = "; ".join(errors[-3:])
    raise RuntimeError(
        f"All {len(model_ids)} available free models failed. Last errors: {summary}"
    )
