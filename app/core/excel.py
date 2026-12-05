# Exportación de tablas a XLSX con hojas Datos, Interpretación y Metadatos.
from __future__ import annotations

import io
import re
import unicodedata
from datetime import UTC, datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill("solid", fgColor="18262E")
SYNTH_FILL = PatternFill("lightUp", fgColor="A86F16", bgColor="FFF7E6")
THIN = Side(style="thin", color="D5DBD6")
INK = "18262E"
MUTED = "4A5A63"
RIVER = "1F6A86"
OCHRE = "7A4E0B"


def _fmt(kind: str, decimals: int) -> str:
    if kind == "integer":
        return "#,##0"
    if kind == "percent":
        return "0." + "0" * max(decimals, 1) + "%"
    if kind == "number":
        return "#,##0" + ("." + "0" * decimals if decimals else "")
    if kind == "datetime":
        return "yyyy-mm-dd hh:mm"
    return "@"


def _safe(value: str) -> str:
    text = str(value)
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else text


def _cell_value(col: dict, value):
    if value is None:
        return None
    if col.get("kind") == "datetime" and isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC).replace(tzinfo=None)
        except ValueError:
            return _safe(value)
    if isinstance(value, str):
        return _safe(value)
    return value


def workbook_bytes(
    *,
    title: str,
    columns: list[dict],
    rows: list[dict],
    source: str,
    notes: list[str] | None = None,
    interpretation: dict | None = None,
    synthetic: bool = False,
    reading_guide: list[str] | None = None,
    figure_label: str | None = None,
    generated_by: str = "",
) -> bytes:
    notes = notes or []
    reading_guide = reading_guide or []
    full_title = f"{figure_label}. {title}" if figure_label else title

    wb = Workbook()
    ws = wb.active
    ws.title = "Datos"
    ws["A1"] = _safe(full_title)
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = _safe(f"Fuente: {source}")
    ws["A3"] = f"Generado: {datetime.now(UTC):%Y-%m-%d %H:%M} UTC por {generated_by or 'usuario'}. Fechas en UTC."
    start = 4
    if synthetic:
        banner = ws.cell(row=start, column=1, value="DATOS SINTÉTICOS: no representan mediciones reales ni constituyen evidencia científica.")
        banner.font = Font(bold=True, color=OCHRE)
        for c in range(1, len(columns) + 1):
            ws.cell(row=start, column=c).fill = SYNTH_FILL
        start += 1
    header = start + 1
    for j, col in enumerate(columns, start=1):
        label = f"{col['label']} ({col['unit']})" if col.get("unit") else col["label"]
        cell = ws.cell(row=header, column=j, value=_safe(label))
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(j)].width = min(max(len(label) + 2, 11), 46)
    for i, row in enumerate(rows, start=header + 1):
        for j, col in enumerate(columns, start=1):
            cell = ws.cell(row=i, column=j, value=_cell_value(col, row.get(col["key"])))
            cell.number_format = _fmt(col.get("kind", "text"), int(col.get("decimals", 2)))
            cell.border = Border(bottom=THIN)
    ws.freeze_panes = ws.cell(row=header + 1, column=1)
    if rows:
        ws.auto_filter.ref = f"A{header}:{get_column_letter(len(columns))}{header + len(rows)}"

    # El pie de interpretación también queda al final de la hoja de datos.
    r = header + len(rows) + 2
    footer: list[tuple[str, bool]] = []
    if reading_guide:
        footer += [("Cómo leer esta tabla", True)] + [(f"• {g}", False) for g in reading_guide]
    if interpretation:
        footer += [("Interpretación", True), (interpretation.get("resumen", ""), False)]
        footer += [(f"• {h}", False) for h in interpretation.get("hallazgos", [])]
        if interpretation.get("significado"):
            footer += [("Qué significa", True), (interpretation["significado"], False)]
        footer += [("Limitaciones", True)] + [(f"• {x}", False) for x in interpretation.get("limitaciones", [])]
    if notes:
        footer += [("Notas metodológicas", True)] + [(f"• {n}", False) for n in notes]
    for text, bold in footer:
        if not text:
            continue
        cell = ws.cell(row=r, column=1, value=_safe(str(text)))
        cell.font = Font(bold=bold, italic=not bold, color=INK if bold else MUTED)
        cell.alignment = Alignment(wrap_text=False, vertical="top")
        r += 1

    explain = wb.create_sheet("Interpretación")
    explain["A1"] = _safe(full_title)
    explain["A1"].font = Font(bold=True, size=15, color=INK)
    explain["A2"] = _safe(f"Fuente: {source}")
    explain.column_dimensions["A"].width = 108
    r = 4
    if synthetic:
        explain.cell(row=r, column=1, value="DATOS SINTÉTICOS: no son evidencia científica.").font = Font(bold=True, color=OCHRE)
        r += 2
    sections: list[tuple[str, list[str]]] = [("Cómo leer la tabla", reading_guide)]
    if interpretation:
        sections += [
            ("Resumen", [interpretation.get("resumen", "")]),
            ("Hallazgos", interpretation.get("hallazgos", [])),
            ("Qué significa", [interpretation.get("significado", "")]),
            ("Limitaciones y precauciones", interpretation.get("limitaciones", [])),
        ]
    if notes:
        sections.append(("Notas metodológicas", notes))
    for heading, paragraphs in sections:
        if not paragraphs:
            continue
        explain.cell(row=r, column=1, value=heading).font = Font(bold=True, color=RIVER, size=12)
        r += 1
        for paragraph in paragraphs:
            if not paragraph:
                continue
            cell = explain.cell(row=r, column=1, value=_safe(paragraph))
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            cell.font = Font(color=MUTED)
            explain.row_dimensions[r].height = min(120, 17 * max(1, (len(str(paragraph)) + 96) // 97))
            r += 1
        r += 1

    meta = wb.create_sheet("Metadatos")
    meta.append(["Campo", "Valor"])
    meta.append(["Título", _safe(full_title)])
    meta.append(["Fuente", _safe(source)])
    meta.append(["Filas", len(rows)])
    meta.append(["Datos sintéticos", "Sí" if synthetic else "No"])
    meta.append(["Alcance", "Registros enviados desde la tabla en pantalla"])
    meta.append(["Interpretación", "Hoja «Interpretación» y pie de la hoja «Datos»"])
    meta.append(["Columnas", _safe("; ".join(f"{c['key']}: {c['label']}" for c in columns))])
    meta.column_dimensions["A"].width = 20
    meta.column_dimensions["B"].width = 100

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def filename(title: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()).strip("_")
    return f"{(slug[:60] or 'tabla').lower()}.xlsx"
