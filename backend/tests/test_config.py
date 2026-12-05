"""Regresión: el backend debe arrancar con exactamente los valores de .env.example (así lo usa docker compose)."""

from pathlib import Path

import pytest

from app.core.config import Settings

ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"


def _env_example() -> dict[str, str]:
    if not ENV_EXAMPLE.exists():
        pytest.skip(
            ".env.example no está disponible en la imagen Docker: vive en la raíz del repositorio, "
            "fuera del contexto de build ./backend. La validación se ejecuta en local/CI."
        )
    out = {}
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


def test_env_example_se_carga_sin_errores(monkeypatch):
    for k, v in _env_example().items():
        monkeypatch.setenv(k, v)
    s = Settings(_env_file=None)
    assert s.cors_origins == ["http://localhost:8080", "http://localhost:5173"]
    assert s.seed_on_start is True and s.email_backend == "outbox" and s.smtp_host in (None, "")


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("http://a.org", ["http://a.org"]),
        (" http://a.org , http://b.org ", ["http://a.org", "http://b.org"]),
        ('["http://a.org","http://b.org"]', ["http://a.org", "http://b.org"]),
    ],
)
def test_cors_origins_acepta_lista_separada_por_comas_o_json(monkeypatch, raw, expected):
    monkeypatch.setenv("CORS_ORIGINS", raw)
    assert Settings(_env_file=None).cors_origins == expected
