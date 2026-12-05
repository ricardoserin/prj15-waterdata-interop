# M03 · Carga de archivos: normalización, reglas de calidad e idempotencia.
from __future__ import annotations

import json
import os
import random
from datetime import date, timedelta

import pytest

from core.api import Api, ApiError

MAPPING = {"station": "estacion", "date": "fecha", "variable": "parametro", "value": "valor", "unit": "unidad"}


def _api() -> Api:
    api = Api()
    api.login("admin", os.environ.get("DEMO_PASSWORD", "Interop#2026"))
    return api


def _csv() -> tuple[bytes, str, str]:
    """Seis filas válidas (una con conversión µg/L→mg/L) y cuatro rechazos.

    Usa segundos aleatorios para que cada ejecución solo colisione consigo misma y no con corridas previas.
    """
    day = date(2026, 1, 1) + timedelta(days=random.randint(0, 250))
    second = random.randint(0, 3599)

    def stamp(step: int) -> str:
        total = second + step * 61
        return f"{day.isoformat()} {total // 3600:02d}:{(total // 60) % 60:02d}:{total % 60:02d}"

    station = "SYN-CA-CHI-01"
    rows = [
        ("estacion", "fecha", "parametro", "valor", "unidad"),
        (station, stamp(0), "DBO5", "10.5", "mg/L"),
        (station, stamp(1), "PH", "7.2", "unidad de pH"),
        (station, stamp(2), "CE", "850", "µS/cm"),
        (station, stamp(3), "DBO5", "9000", "µg/L"),
        (station, stamp(4), "TURB", "12", "NTU"),
        (station, stamp(5), "OD", "6.4", "mg/L"),
        ("NO-EXISTE", stamp(0), "DBO5", "5", "mg/L"),
        (station, "31/02/2026", "DBO5", "7", "mg/L"),
        (station, stamp(0), "DBO5", "abc", "mg/L"),
        (station, stamp(0), "DBO5", "10.5", "mg/L"),
    ]
    content = "\n".join(",".join(r) for r in rows).encode("utf-8")
    return content, station, stamp(0)

def test_preview_columnas():
    api = _api()
    content, _, _ = _csv()
    preview = api.post_multipart("/api/ingest/preview", {"file": ("demo.csv", content, "text/csv")}, {})
    assert preview["columns"] == ["estacion", "fecha", "parametro", "valor", "unidad"]
    assert preview["rows"] == 10


def test_carga_y_calidad():
    api = _api()
    content, station, _ = _csv()
    before = api.get("/api/observations", {"station": station, "limit": 1})["total"]
    batch = api.post_multipart(
        "/api/ingest/batches",
        {"file": ("demo.csv", content, "text/csv")},
        {"source": "ANA", "mapping": json.dumps(MAPPING)},
        timeout=180,
    )
    assert batch["status"] == "completed"
    # El conjunto tiene 4 rechazos deterministas; las filas válidas se cargan salvo que ya existan de ejecuciones previas.
    assert batch["rows_loaded"] >= 1
    assert batch["rows_loaded"] + batch["rows_rejected"] == batch["rows_received"]
    assert batch["stored_path"].startswith("/data/storage/ingest/")
    rules = {f["rule"] for f in batch["findings"]}
    assert {"estacion_desconocida", "fecha_invalida", "valor_no_numerico", "duplicado_en_archivo"} <= rules
    after = api.get("/api/observations", {"station": station, "limit": 1})["total"]
    assert after >= before + batch["rows_loaded"]
    # El valor en µg/L se normalizó a mg/L (9000 µg/L → 9 mg/L).
    sample = api.get("/api/observations", {"station": station, "variable": "DBO5", "limit": 200})["items"]
    assert any(abs((o["value"] or 0) - 9.0) < 0.001 and o["raw_value"] == "9000" for o in sample)


def test_archivo_identico_no_se_duplica():
    api = _api()
    content, _, _ = _csv()
    api.post_multipart(
        "/api/ingest/batches",
        {"file": ("demo.csv", content, "text/csv")},
        {"source": "ANA", "mapping": json.dumps(MAPPING)},
        timeout=180,
    )
    with pytest.raises(ApiError) as exc:
        api.post_multipart(
            "/api/ingest/batches",
            {"file": ("demo.csv", content, "text/csv")},
            {"source": "ANA", "mapping": json.dumps(MAPPING)},
            timeout=180,
        )
    assert exc.value.status == 409


def test_mapeo_incompleto():
    api = _api()
    content, _, _ = _csv()
    with pytest.raises(ApiError) as exc:
        api.post_multipart(
            "/api/ingest/batches",
            {"file": ("demo.csv", content, "text/csv")},
            {"source": "ANA", "mapping": json.dumps({"station": "estacion"})},
            timeout=120,
        )
    assert exc.value.status == 422
