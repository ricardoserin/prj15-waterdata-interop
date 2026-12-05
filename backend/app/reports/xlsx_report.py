"""Informe XLSX con openpyxl: una hoja por tabla, figuras y metadatos."""

from __future__ import annotations

import io
import re
from datetime import UTC

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.reports.content import Report

HEADER = PatternFill("solid", fgColor="18262E")
BAND = PatternFill("solid", fgColor="F3F7F8")
SYNTH = PatternFill("lightUp", fgColor="A86F16", bgColor="FFF7E6")
THIN = Side(style="thin", color="D5DBD6")
INK = "18262E"
MUTED = "4A5A63"
RIVER = "1F6A86"


def _sheet_name(title: str, used: set[str]) -> str:
    base = re.sub(r"[\\/*?:\[\]]", "", title)[:28].strip() or "Tabla"
    name, i = base, 2
    while name in used:
        name = f"{base[:26]}_{i}"
        i += 1
    used.add(name)
    return name


def render(report: Report) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 46
    ws.column_dimensions["C"].width = 52
    ws["A1"] = report.title
    ws["A1"].font = Font(bold=True, size=18, color=INK)
    ws["A2"] = report.subtitle
    ws["A2"].font = Font(size=10, color=MUTED)
    ws["A4"] = "Generado"
    ws["B4"] = report.generated_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    ws["A5"] = "Usuario"
    ws["B5"] = report.username
    r = 6
    for f in report.filters:
        ws.cell(row=r, column=1, value="Filtro")
        ws.cell(row=r, column=2, value=f)
        r += 1
    for row in ws.iter_rows(min_row=4, max_row=r - 1, min_col=1, max_col=1):
        row[0].font = Font(bold=True, color=RIVER, size=9)
    if report.banner:
        cell = ws.cell(row=r + 1, column=1, value=report.banner)
        cell.font = Font(bold=True, color="5D3D0C")
        cell.fill = SYNTH
        ws.merge_cells(start_row=r + 1, start_column=1, end_row=r + 1, end_column=3)
        r += 2

    ws.cell(row=r + 1, column=1, value="Indicador").font = Font(bold=True, color="FFFFFF")
    ws.cell(row=r + 1, column=2, value="Valor").font = Font(bold=True, color="FFFFFF")
    ws.cell(row=r + 1, column=3, value="Lectura").font = Font(bold=True, color="FFFFFF")
    for c in range(1, 4):
        ws.cell(row=r + 1, column=c).fill = HEADER
    kpi_row = r + 2
    for kpi in report.kpis:
        ws.cell(row=kpi_row, column=1, value=kpi["label"]).font = Font(size=9)
        ws.cell(row=kpi_row, column=2, value=str(kpi["value"])).font = Font(bold=True, size=11, color=INK)
        ws.cell(row=kpi_row, column=3, value=kpi.get("hint", "")).font = Font(size=8.5, color=MUTED)
        kpi_row += 1

    used: set[str] = {"Resumen"}
    for block in report.tables:
        sheet = wb.create_sheet(_sheet_name(f"T{block.number} {block.title}", used))
        sheet["A1"] = f"Tabla {block.number}. {block.title}"
        sheet["A1"].font = Font(bold=True, size=13, color=INK)
        sheet["A2"] = f"Fuente: {block.source}"
        sheet["A2"].font = Font(size=8.5, color=MUTED)
        header_row = 4
        for j, col in enumerate(block.columns, start=1):
            cell = sheet.cell(row=header_row, column=j, value=col["label"])
            cell.font = Font(bold=True, color="FFFFFF", size=9)
            cell.fill = HEADER
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            sheet.column_dimensions[get_column_letter(j)].width = min(max(len(col["label"]) + 4, 12), 42)
        for i, row in enumerate(block.rows, start=header_row + 1):
            for j, col in enumerate(block.columns, start=1):
                value = row.get(col["key"])
                if col.get("percent") and isinstance(value, (int, float)):
                    cell = sheet.cell(row=i, column=j, value=value)
                    cell.number_format = "0.0%"
                elif isinstance(value, (int, float)):
                    cell = sheet.cell(row=i, column=j, value=value)
                    cell.number_format = "#,##0." + "0" * int(col.get("decimals", 2))
                else:
                    cell = sheet.cell(row=i, column=j, value="—" if value is None else str(value))
                cell.font = Font(size=8.5)
                cell.border = Border(bottom=THIN)
                if i % 2 == 0:
                    cell.fill = BAND
        sheet.freeze_panes = sheet.cell(row=header_row + 1, column=1)
        if block.rows:
            sheet.auto_filter.ref = f"A{header_row}:{get_column_letter(len(block.columns))}{header_row + len(block.rows)}"
        r = header_row + len(block.rows) + 2
        sheet.cell(row=r, column=1, value="Interpretación").font = Font(bold=True, color=RIVER)
        r += 1
        for text in (block.interpretation.get("resumen"), *block.interpretation.get("hallazgos", []),
                     block.interpretation.get("significado"), *block.interpretation.get("limitaciones", [])):
            if not text:
                continue
            cell = sheet.cell(row=r, column=1, value=text)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            cell.font = Font(size=8.2, color=MUTED)
            sheet.merge_cells(start_row=r, start_column=1, end_row=r, end_column=min(len(block.columns), 6))
            r += 1

    if report.figures:
        fig_sheet = wb.create_sheet("Figuras")
        fig_sheet.column_dimensions["A"].width = 110
        row = 1
        for fig in report.figures:
            fig_sheet.cell(row=row, column=1, value=f"Figura {fig.number}. {fig.title}").font = Font(bold=True, size=12, color=INK)
            row += 1
            image = XLImage(io.BytesIO(fig.png))
            ratio = image.height / image.width
            image.width = 760
            image.height = int(760 * ratio)
            fig_sheet.add_image(image, f"A{row}")
            row += int(image.height / 20) + 3
            fig_sheet.cell(row=row, column=1, value=f"Fuente: {fig.source}").font = Font(size=8, color=MUTED)
            row += 2

    interp = wb.create_sheet("Interpretaciones")
    interp.column_dimensions["A"].width = 18
    interp.column_dimensions["B"].width = 112
    interp["A1"] = "Interpretación de tablas y figuras"
    interp["A1"].font = Font(bold=True, size=14, color=INK)
    r = 3
    for block in list(report.tables) + list(report.figures):
        label = f"Tabla {block.number}" if hasattr(block, "columns") else f"Figura {block.number}"
        interp.cell(row=r, column=1, value=label).font = Font(bold=True, color=RIVER)
        interp.cell(row=r, column=2, value=block.title).font = Font(bold=True, color=INK)
        r += 1
        data = block.interpretation
        for key in ("resumen", "hallazgos", "significado", "limitaciones"):
            values = data.get(key)
            if not values:
                continue
            for item in values if isinstance(values, list) else [values]:
                cell = interp.cell(row=r, column=2, value=str(item))
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                cell.font = Font(size=8.4, color=MUTED)
                r += 1
        r += 1

    meta = wb.create_sheet("Metadatos")
    meta.column_dimensions["A"].width = 26
    meta.column_dimensions["B"].width = 100
    rows = [
        ("Título", report.title),
        ("Subtítulo", report.subtitle),
        ("Tipo", report.kind),
        ("Generado (UTC)", report.generated_at.strftime("%Y-%m-%d %H:%M")),
        ("Usuario", report.username),
        ("Filtros", "; ".join(report.filters)),
        ("Datos sintéticos", "Sí" if report.banner else "No"),
        ("Tablas", len(report.tables)),
        ("Figuras", len(report.figures)),
    ]
    for i, (key, value) in enumerate(rows, start=1):
        meta.cell(row=i, column=1, value=key).font = Font(bold=True, color=RIVER, size=9)
        meta.cell(row=i, column=2, value=str(value)).font = Font(size=9)
        meta.cell(row=i, column=2).alignment = Alignment(wrap_text=True, vertical="top")
    r = len(rows) + 2
    meta.cell(row=r, column=1, value="Notas").font = Font(bold=True, color=RIVER)
    for note in report.notes:
        r += 1
        cell = meta.cell(row=r, column=2, value=note)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        cell.font = Font(size=8.6, color=MUTED)

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
