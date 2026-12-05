# M09 · Integración de lenguaje natural (OpenAI/Gemini).
from __future__ import annotations

import os

import pytest

from core.api import Api, ApiError


def _api() -> Api:
    api = Api()
    api.login("admin", os.environ.get("DEMO_PASSWORD", "Interop#2026"))
    return api


def test_estado_no_expone_secretos():
    api = _api()
    status = api.get("/api/llm/status")
    assert "configured" in status
    assert "available" in status
    assert "model" in status
    # Nunca se devuelven claves.
    text = str(status)
    assert "sk-" not in text.lower()


def test_pregunta_vacia_rechazada():
    api = _api()
    with pytest.raises(ApiError) as exc:
        api.post("/api/llm/ask", {"question": "?"})
    assert exc.value.status == 422


def test_sin_proveedor_responde_503():
    api = _api()
    status = api.get("/api/llm/status")
    if status["configured"]:
        pytest.skip("Hay un proveedor configurado en el entorno")
    with pytest.raises(ApiError) as exc:
        api.post("/api/llm/narrate", {"context": {"title": "Prueba"}, "kind": "figura"})
    assert exc.value.status == 503
    with pytest.raises(ApiError) as exc2:
        api.post("/api/llm/ask", {"question": "cuántas observaciones hay"})
    assert exc2.value.status == 503


def test_boton_explicar_visible_con_proveedor():
    from streamlit.testing.v1 import AppTest

    def page() -> None:
        from core import ui

        ui.ai_explain({"kind": "figura", "title": "Prueba", "source": "M10", "interpretation": {}}, "test")

    at = AppTest.from_function(page)
    at.session_state["preferences"] = {"compact_synthetic": False, "llm_provider": "auto", "llm": {"configured": True, "provider": "mock", "model": "mock"}}
    at.run()
    assert not at.exception
    assert len(at.button) >= 1


def test_preferencias_persisten():
    api = _api()
    pref = api.get("/api/preferences")
    assert "compact_synthetic" in pref and "llm_provider" in pref and "llm" in pref
    original = (pref["compact_synthetic"], pref["llm_provider"])
    try:
        updated = api.put("/api/preferences", {"compact_synthetic": True, "llm_provider": "gemini"})
        assert updated["compact_synthetic"] is True
        assert updated["llm_provider"] == "gemini"
    finally:
        api.put("/api/preferences", {"compact_synthetic": original[0], "llm_provider": original[1]})
