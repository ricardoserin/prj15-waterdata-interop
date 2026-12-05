# Pruebas de la capa de presentación (se ejecutan dentro del contenedor `app`).
from __future__ import annotations

from io import BytesIO

from openpyxl import load_workbook

from core import excel


def test_workbook_estructura_y_hojas():
    data = excel.workbook_bytes(
        title="Excedencias por parámetro",
        figure_label="Tabla 1",
        columns=[
            {"key": "name", "label": "Parámetro", "kind": "text"},
            {"key": "rate", "label": "Tasa", "unit": "%", "kind": "percent", "decimals": 1},
            {"key": "n", "label": "Registros", "kind": "integer"},
        ],
        rows=[{"name": "DBO5", "rate": 0.1234, "n": 1500}, {"name": "pH", "rate": 0.02, "n": 900}],
        source="PRJ-15 · prueba",
        notes=["Nota metodológica"],
        reading_guide=["Lea la tasa como proporción del total"],
        interpretation={
            "resumen": "Resumen de prueba.",
            "hallazgos": ["Hallazgo uno."],
            "significado": "Significado de prueba.",
            "limitaciones": ["Limitación uno."],
        },
        synthetic=True,
        generated_by="pytest",
    )
    wb = load_workbook(BytesIO(data))
    assert wb.sheetnames == ["Datos", "Interpretación", "Metadatos"]
    datos = wb["Datos"]
    assert "DATOS SINTÉTICOS" in (datos["A4"].value or "")
    assert datos["A4"].fill.fgColor.rgb.endswith("A86F16") or datos["A4"].fill.fgColor.theme is not None
    # encabezado en la fila 6 (título, fuente, generado, aviso, blanco)
    header = [datos.cell(row=6, column=c).value for c in range(1, 4)]
    assert header[0].startswith("Parámetro")
    assert header[1].startswith("Tasa (%)")
    assert datos.cell(row=7, column=2).value == 0.1234
    assert datos.cell(row=7, column=2).number_format.endswith("%")
    assert datos.cell(row=7, column=3).value == 1500
    # el pie de interpretación viaja en la hoja
    texts = [datos.cell(row=r, column=1).value for r in range(1, datos.max_row + 1)]
    assert any("Resumen de prueba" in (t or "") for t in texts)


def test_workbook_sin_sintetico_no_pone_aviso():
    data = excel.workbook_bytes(
        title="Sin aviso",
        columns=[{"key": "x", "label": "X", "kind": "number"}],
        rows=[{"x": 1.5}],
        source="PRJ-15",
        synthetic=False,
    )
    wb = load_workbook(BytesIO(data))
    datos = wb["Datos"]
    assert "DATOS SINTÉTICOS" not in str(datos["A4"].value)
    assert wb["Metadatos"].cell(row=5, column=2).value == "No"


def test_nombre_de_archivo_seguro():
    assert excel.filename("Tasa de excedencias / DBO5 (2021-2025)").endswith(".xlsx")
    assert " " not in excel.filename("Tasa de excedencias")
