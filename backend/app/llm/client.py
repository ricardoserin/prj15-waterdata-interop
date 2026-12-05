"""Cliente de modelos de lenguaje (OpenAI y Gemini) sin SDK, solo biblioteca estándar.

La clave vive en el entorno (.env). Nunca se registra en la bitácora ni se devuelve por la API.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from app.core.config import get_settings


class LLMError(RuntimeError):
    def __init__(self, message: str, status: int = 503):
        super().__init__(message)
        self.status = status


@dataclass
class Reply:
    text: str
    provider: str
    model: str
    latency_ms: int

    def meta(self) -> dict:
        return {"provider": self.provider, "model": self.model, "latency_ms": self.latency_ms}


def resolve_provider() -> str | None:
    settings = get_settings()
    if settings.llm_provider == "none":
        return None
    if settings.llm_provider == "mock":
        return "mock"
    if settings.llm_provider == "openai":
        return "openai" if settings.openai_api_key else None
    if settings.llm_provider == "gemini":
        return "gemini" if settings.gemini_api_key else None
    if settings.openai_api_key:
        return "openai"
    if settings.gemini_api_key:
        return "gemini"
    return None


def status() -> dict:
    settings = get_settings()
    provider = resolve_provider()
    model = {
        "openai": settings.openai_model,
        "gemini": settings.gemini_model,
        "mock": "mock",
    }.get(provider or "", None)
    return {
        "configured": provider is not None,
        "provider": provider,
        "model": model,
        "available": {
            "openai": bool(settings.openai_api_key),
            "gemini": bool(settings.gemini_api_key),
            "mock": settings.llm_provider == "mock",
        },
        "max_tokens": settings.llm_max_tokens,
        "timeout_seconds": settings.llm_timeout_seconds,
    }


def effective_status(selected: str) -> dict:
    """Estado del proveedor efectivamente elegido (auto/openai/gemini/mock)."""
    settings = get_settings()
    base = status()
    if selected in ("openai", "gemini", "mock"):
        has_key = {
            "openai": bool(settings.openai_api_key),
            "gemini": bool(settings.gemini_api_key),
            "mock": settings.llm_provider == "mock",
        }[selected]
        model = {"openai": settings.openai_model, "gemini": settings.gemini_model, "mock": "mock"}[selected]
        base["selected"] = selected
        base["configured"] = has_key
        base["provider"] = selected if has_key else None
        base["model"] = model if has_key else None
        return base
    base["selected"] = "auto"
    return base


def _post(url: str, payload: dict, headers: dict[str, str], timeout: int) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 — URL configurada
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = json.loads(exc.read().decode("utf-8"))
            detail = (body.get("error") or {}).get("message") or body.get("message") or ""
        except Exception:  # noqa: BLE001
            detail = ""
        # Se conserva el código real del proveedor para que 503/504 disparen el reintento y 429 (cuota) se muestre tal cual.
        status_code = exc.code if exc.code in (400, 401, 403, 404, 408, 429, 500, 502, 503, 504) else 502
        raise LLMError(f"El proveedor respondió {exc.code}. {detail[:200]}".strip(), status=status_code) from None
    except urllib.error.URLError as exc:
        raise LLMError(f"No se pudo contactar al proveedor: {exc.reason}", status=502) from None
    except TimeoutError:
        raise LLMError("El proveedor no respondió a tiempo.", status=504) from None


def _openai(system: str, user: str, max_tokens: int) -> Reply:
    settings = get_settings()
    started = time.perf_counter()
    payload = {
        "model": settings.openai_model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0.2,
        "max_tokens": max_tokens,
    }
    data = _post(
        settings.openai_base_url.rstrip("/") + "/chat/completions",
        payload,
        {"Authorization": f"Bearer {settings.openai_api_key}"},
        settings.llm_timeout_seconds,
    )
    text = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    return Reply(text.strip(), "openai", settings.openai_model, int((time.perf_counter() - started) * 1000))


def _gemini(system: str, user: str, max_tokens: int) -> Reply:
    settings = get_settings()
    started = time.perf_counter()
    model = settings.gemini_model
    url = f"{settings.gemini_base_url.rstrip('/')}/models/{urllib.parse.quote(model)}:generateContent?key={settings.gemini_api_key}"
    payload = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": max_tokens},
    }
    data = _post(url, payload, {}, settings.llm_timeout_seconds)
    candidates = data.get("candidates") or []
    parts = ((candidates[0] if candidates else {}).get("content") or {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts)
    if not text:
        raise LLMError("El proveedor devolvió una respuesta vacía.", status=502)
    return Reply(text.strip(), "gemini", model, int((time.perf_counter() - started) * 1000))


def _mock(system: str, user: str, max_tokens: int) -> Reply:
    started = time.perf_counter()
    snippet = " ".join(user.split())[:180]
    text = (
        "[respuesta simulada] El modelo no está conectado: esto es una prueba del circuito. "
        f"Contexto recibido: {snippet}"
    )
    return Reply(text, "mock", "mock", int((time.perf_counter() - started) * 1000))


def complete(system: str, user: str, *, max_tokens: int | None = None, provider: str | None = None) -> Reply:
    settings = get_settings()
    if provider in ("openai", "gemini", "mock"):
        if provider == "openai" and not settings.openai_api_key:
            raise LLMError("OPENAI_API_KEY no está definido en el .env.", status=503)
        if provider == "gemini" and not settings.gemini_api_key:
            raise LLMError("GEMINI_API_KEY no está definido en el .env.", status=503)
        selected = provider
    else:
        selected = resolve_provider()
    if selected is None:
        raise LLMError(
            "No hay proveedor de lenguaje configurado. Defina OPENAI_API_KEY o GEMINI_API_KEY en el .env y reinicie.",
            status=503,
        )
    tokens = max_tokens or settings.llm_max_tokens
    last: LLMError | None = None
    for attempt in (0, 1):
        try:
            if selected == "openai":
                return _openai(system, user, tokens)
            if selected == "gemini":
                return _gemini(system, user, tokens)
            return _mock(system, user, tokens)
        except LLMError as exc:
            # 503/504 son sobrecarga o tiempo de espera: un reintento suele bastar.
            if exc.status in (503, 504) and attempt == 0:
                last = exc
                time.sleep(0.8)
                continue
            raise
    raise last or LLMError("El proveedor no respondió.", status=504)
