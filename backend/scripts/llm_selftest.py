"""Autoprueba del circuito de lenguaje con el proveedor simulado (sin claves).

Uso: docker compose exec backend python scripts/llm_selftest.py
Verifica: resolución de proveedor, narrate y el flujo pregunta → plan → ejecución → respuesta.
"""

from __future__ import annotations

import os

os.environ["LLM_PROVIDER"] = "mock"

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.db.session import SessionLocal  # noqa: E402
from app.llm import client, service  # noqa: E402


def main() -> None:
    print("status:", client.status())
    reply = client.complete("Sistema", "Di solo: hola")
    print(f"complete: provider={reply.provider} model={reply.model} latency={reply.latency_ms}ms")
    print(f"  texto: {reply.text[:90]}")

    narration = service.narrate(
        {"title": "Excedencias por parámetro", "interpretation": {"resumen": "DBO5 supera el ECA en 97 registros."}},
        "figura",
    )
    print(f"narrate: {narration['provider']}/{narration['model']} -> {narration['text'][:90]}")

    with SessionLocal() as db:
        result = service.ask(db, "¿Cuántas observaciones hay en total?")
        print(f"ask: intent={result['plan']['intent']} fallback={result['used_fallback']}")
        print(f"  answer: {result['answer'][:120]}")
        print(f"  filas de tabla: {len(result['table']['rows'])} · columnas: {result['table']['columns']}")


if __name__ == "__main__":
    main()
