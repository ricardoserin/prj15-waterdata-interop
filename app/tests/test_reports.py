# Informes: los tres formatos y los tres tipos se generan y abren.
from __future__ import annotations

import os

import pytest

from core.api import Api, ApiError


def _api(user: str = "admin") -> Api:
    api = Api()
    api.login(user, os.environ.get("DEMO_PASSWORD", "Interop#2026"))
    return api


CASES = [
    ("operational", "pdf", b"%PDF"),
    ("operational", "docx", b"PK\x03\x04"),
    ("operational", "xlsx", b"PK\x03\x04"),
    ("management", "pdf", b"%PDF"),
    ("management", "docx", b"PK\x03\x04"),
    ("management", "xlsx", b"PK\x03\x04"),
    ("scientific", "pdf", b"%PDF"),
    ("audit", "pdf", b"%PDF"),
    ("audit", "docx", b"PK\x03\x04"),
    ("audit", "xlsx", b"PK\x03\x04"),
    ("scientific", "docx", b"PK\x03\x04"),
    ("scientific", "xlsx", b"PK\x03\x04"),
]


@pytest.mark.parametrize("kind,fmt,magic", CASES)
def test_informe_se_genera(kind, fmt, magic):
    api = _api()
    data, _ = api.get_bytes(f"/api/reports/{kind}.{fmt}", timeout=240)
    assert data[: len(magic)] == magic
    assert len(data) > 15_000


def test_informe_docx_tiene_tablas_e_imagenes():
    from io import BytesIO
    import zipfile

    api = _api()
    data, _ = api.get_bytes("/api/reports/management.docx", timeout=240)
    with zipfile.ZipFile(BytesIO(data)) as package:
        names = package.namelist()
        assert "word/document.xml" in names
        assert any(name.startswith("word/media/") for name in names)
        xml = package.read("word/document.xml").decode("utf-8")
    assert "Interpretación y explicabilidad" in xml
    assert "SINTÉTICOS" in xml
    assert xml.count("<w:tbl>") >= 3


def test_informe_xlsx_tiene_hojas():
    from io import BytesIO

    from openpyxl import load_workbook

    api = _api()
    data, _ = api.get_bytes("/api/reports/scientific.xlsx", timeout=240)
    wb = load_workbook(BytesIO(data))
    assert "Resumen" in wb.sheetnames
    assert "Interpretaciones" in wb.sheetnames
    assert len(wb.sheetnames) >= 6


def test_sin_permiso_no_genera_informe():
    api = _api("consulta")
    with pytest.raises(ApiError) as exc:
        api.get_bytes("/api/reports/management.pdf", timeout=120)
    assert exc.value.status == 403
