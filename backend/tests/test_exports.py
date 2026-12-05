import io

from openpyxl import load_workbook


def _spec(**kw):
    base = {
        "title": "Excedencias ECA por parámetro",
        "figure_label": "Tabla 1",
        "columns": [
            {"key": "name", "label": "Parámetro"},
            {"key": "n", "label": "Observaciones", "kind": "integer"},
            {"key": "rate", "label": "Excedencia", "kind": "percent", "decimals": 1},
            {"key": "eca", "label": "Umbral ECA", "unit": "mg/L", "kind": "number", "decimals": 3},
        ],
        "rows": [
            {"name": "Arsénico total", "n": 1158, "rate": 0.0406, "eca": 0.1},
            {"name": "Plomo total", "n": 1162, "rate": 0.06, "eca": 0.05},
        ],
        "source": "Interop Ambiental · /api/dashboard/exceedances",
        "notes": ["IC 95 % de Wilson."],
        "interpretation": {"resumen": "Resumen X", "hallazgos": ["H1"], "significado": "S", "limitaciones": ["L1"]},
        "synthetic": True,
    }
    return base | kw


def test_exporta_xlsx_con_formato_e_interpretacion(client, tokens):
    r = client.post("/api/export/table.xlsx", headers=tokens["consulta"], json=_spec())
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert 'filename="Excedencias_ECA_por_parametro.xlsx"' in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb["Datos"]
    values = [c.value for row in ws.iter_rows() for c in row if c.value is not None]
    assert "Tabla 1. Excedencias ECA por parámetro" in values
    assert "Umbral ECA (mg/L)" in values and "Arsénico total" in values
    assert any(isinstance(v, str) and v.startswith("DATOS SINTÉTICOS") for v in values)
    assert "Interpretación" in values and "• H1" in values and "• IC 95 % de Wilson." in values
    rate_cell = next(c for row in ws.iter_rows() for c in row if c.value == 0.0406)
    assert rate_cell.number_format == "0.0%"
    assert wb["Metadatos"]["B5"].value == "Sí"


def test_exportacion_requiere_sesion_y_valida(client, tokens):
    assert client.post("/api/export/table.xlsx", json=_spec()).status_code == 401
    assert client.post("/api/export/table.xlsx", headers=tokens["consulta"], json=_spec(columns=[])).status_code == 422


def test_xlsx_incluye_guia_en_hoja_de_interpretacion_y_neutraliza_formulas(client, tokens):
    r = client.post(
        "/api/export/table.xlsx", headers=tokens["consulta"],
        json=_spec(
            reading_guide=["Cada fila es un registro; los valores son porcentajes."],
            rows=[{"name": "=HYPERLINK(\"http://malicioso\")", "n": 9, "rate": 0.2, "eca": 0.1}],
        ),
    )
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert "Interpretacion" in wb.sheetnames
    explain_values = [cell.value for row in wb["Interpretacion"].iter_rows() for cell in row if cell.value]
    assert "Cómo leer la tabla" in explain_values
    assert "Cada fila es un registro; los valores son porcentajes." in explain_values
    assert "Interpretar con precaución" not in explain_values  # usa solo los textos recibidos
    name_cell = next(c for row in wb["Datos"].iter_rows() for c in row if c.value and isinstance(c.value, str) and "HYPERLINK" in c.value)
    assert name_cell.data_type != "f"
