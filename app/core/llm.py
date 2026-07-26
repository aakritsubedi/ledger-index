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
OPENAI_BASE_URL = "https://api.openai.com/v1"
MODELS_CACHE_SECONDS = 300
SUPPORTED_PROVIDERS = {"openrouter", "openai"}

T = TypeVar("T", bound=BaseModel)


def _env(name: str, default: Optional[str] = None) -> Optional[str]:
    value = os.environ.get(name, default)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _provider_name() -> str:
    provider = _env("AI_PROVIDER", "openrouter")
    if provider is None:
        return "openrouter"
    provider = provider.casefold()
    if provider not in SUPPORTED_PROVIDERS:
        raise RuntimeError(
            f"Unsupported AI_PROVIDER={provider!r}. Use one of: openrouter, openai."
        )
    return provider


def _provider_api_key(provider: str) -> Optional[str]:
    if provider == "openai":
        return _env("OPENAI_API_KEY")
    return _env("OPENROUTER_API_KEY")


def _provider_client(provider: str) -> OpenAI:
    api_key = _provider_api_key(provider)
    if provider == "openai":
        return OpenAI(api_key=api_key, base_url=OPENAI_BASE_URL)
    return OpenAI(api_key=api_key, base_url=OPENROUTER_BASE_URL)


def _provider_model(provider: str) -> Optional[str]:
    if provider == "openai":
        return _env("OPENAI_MODEL")
    return _env("OPENROUTER_MODEL")


PROVIDER = _provider_name()
client = _provider_client(PROVIDER)

_models_cache: tuple[float, list[dict]] = (0, [])
_models_lock = Lock()


def _request_headers(provider: str) -> dict[str, str]:
    headers = {"Accept": "application/json"}
    api_key = _provider_api_key(provider)
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _fetch_free_models() -> list[dict]:
    """Return every currently listed free text-generation model from OpenRouter."""
    headers = _request_headers("openrouter")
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


def _openrouter_model_ids(response_format: Optional[Type[BaseModel]]) -> list[str]:
    configured_model = _provider_model("openrouter")
    if configured_model:
        return [configured_model]

    models = get_free_models()
    if response_format:
        # Try models advertising structured-output support first, while retaining
        # every other free text model as a fallback.
        models.sort(
            key=lambda model: "response_format" not in model.get("supported_parameters", [])
        )
    return [model["id"] for model in models]


def _ensure_openai_model() -> str:
    model = _provider_model("openai")
    if not model:
        raise RuntimeError(
            "OPENAI_MODEL is required when AI_PROVIDER=openai."
        )
    return model


def _call_model(
    model_id: str,
    messages: list[dict],
    temperature: float,
    response_format: Optional[Type[T]],
) -> Union[str, T]:
    request_headers = {}
    if PROVIDER == "openrouter":
        request_headers["HTTP-Referer"] = "http://localhost:8000"

    if response_format:
        response = client.beta.chat.completions.parse(
            model=model_id,
            messages=messages,
            temperature=temperature,
            response_format=response_format,
            extra_headers=request_headers or None,
        )
        return response.choices[0].message.parsed

    response = client.chat.completions.create(
        model=model_id,
        messages=messages,
        temperature=temperature,
        extra_headers=request_headers or None,
    )
    return response.choices[0].message.content


def generate_chat_completion(
    messages: list[dict],
    temperature: float = 0.2,
    response_format: Optional[Type[T]] = None,
    max_retries: Optional[int] = None,
) -> Union[str, T]:
    """Generate a completion using the provider configured in the environment."""
    if PROVIDER == "openai":
        model_id = _ensure_openai_model()
        return _call_model(model_id, messages, temperature, response_format)

    model_ids = _openrouter_model_ids(response_format)
    if max_retries is not None:
        model_ids = model_ids[: max_retries + 1]

    errors: list[str] = []
    for attempt, model_id in enumerate(model_ids, start=1):
        print(f"Routing request to: {model_id} ({attempt}/{len(model_ids)})")
        try:
            return _call_model(model_id, messages, temperature, response_format)
        except Exception as exc:
            print(f"Error with {model_id}: {exc}")
            errors.append(f"{model_id}: {exc}")
            if attempt < len(model_ids):
                print(f"Trying next free model... ({len(model_ids) - attempt} remaining)")

    summary = "; ".join(errors[-3:])
    raise RuntimeError(
        f"All {len(model_ids)} available free models failed. Last errors: {summary}"
    )
