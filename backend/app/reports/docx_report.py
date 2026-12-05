"""Informe DOCX con python-docx."""

from __future__ import annotations

import io

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from app.reports.content import Report

INK = RGBColor(0x18, 0x26, 0x2E)
INK2 = RGBColor(0x4A, 0x5A, 0x63)
RIVER = RGBColor(0x1F, 0x6A, 0x86)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)


def _shade(cell, fill: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def _field(paragraph, code: str) -> None:
    run = paragraph.add_run()
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), f" {code} ")
    inner = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    inner.append(text)
    fld.append(inner)
    run._r.addnext(fld)


def _value(row: dict, col: dict) -> str:
    value = row.get(col["key"])
    if value is None:
        return "—"
    if col.get("percent") and isinstance(value, (int, float)):
        return f"{value * 100:.1f} %"
    if isinstance(value, float):
        return f"{value:,.{int(col.get('decimals', 2))}f}"
    return str(value)


def _table(doc, block) -> None:
    table = doc.add_table(rows=1, cols=len(block.columns))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    header = table.rows[0]
    for i, col in enumerate(block.columns):
        cell = header.cells[i]
        cell.text = ""
        run = cell.paragraphs[0].add_run(col["label"])
        run.bold = True
        run.font.size = Pt(7.8)
        run.font.color.rgb = WHITE
        _shade(cell, "18262E")
    for r in block.rows:
        row = table.add_row()
        for i, col in enumerate(block.columns):
            cell = row.cells[i]
            cell.text = ""
            run = cell.paragraphs[0].add_run(_value(r, col))
            run.font.size = Pt(7.6)
    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(0)


def _interpretation(doc, data: dict) -> None:
    if not data:
        return
    heading = doc.add_paragraph()
    run = heading.add_run("Interpretación y explicabilidad")
    run.bold = True
    run.font.size = Pt(8.5)
    run.font.color.rgb = RIVER
    if data.get("resumen"):
        p = doc.add_paragraph(data["resumen"])
        p.paragraph_format.space_after = Pt(2)
        for r in p.runs:
            r.font.size = Pt(8.8)
    for item in data.get("hallazgos", []):
        p = doc.add_paragraph(item, style="List Bullet")
        for r in p.runs:
            r.font.size = Pt(8.6)
    if data.get("significado"):
        p = doc.add_paragraph()
        run = p.add_run("Qué significa. ")
        run.bold = True
        run.font.size = Pt(8.8)
        run2 = p.add_run(data["significado"])
        run2.font.size = Pt(8.8)
    for item in data.get("limitaciones", []):
        p = doc.add_paragraph(f"Limitación: {item}", style="List Bullet")
        for r in p.runs:
            r.font.size = Pt(8.2)
            r.italic = True
            r.font.color.rgb = INK2


def render(report: Report) -> bytes:
    doc = Document()
    section = doc.sections[0]
    section.left_margin = section.right_margin = Cm(2)
    section.top_margin = section.bottom_margin = Cm(1.8)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(9.5)
    normal.font.color.rgb = INK

    p = doc.add_paragraph()
    run = p.add_run("PRJ-15 · INTEROPERABILIDAD AMBIENTAL")
    run.font.size = Pt(8)
    run.font.color.rgb = RIVER
    run.bold = True
    title = doc.add_heading(report.title, level=0)
    for r in title.runs:
        r.font.color.rgb = INK
    sub = doc.add_paragraph(report.subtitle)
    for r in sub.runs:
        r.font.size = Pt(10)
        r.font.color.rgb = INK2

    meta = doc.add_table(rows=0, cols=2)
    rows = [("Generado", report.generated_at.strftime("%Y-%m-%d %H:%M UTC")), ("Usuario", report.username)] + [("Filtro", f) for f in report.filters]
    for name, value in rows:
        cells = meta.add_row().cells
        r = cells[0].paragraphs[0].add_run(name)
        r.bold = True
        r.font.size = Pt(8)
        r.font.color.rgb = RIVER
        r2 = cells[1].paragraphs[0].add_run(value)
        r2.font.size = Pt(8)
    if report.banner:
        banner = doc.add_paragraph()
        run = banner.add_run(report.banner)
        run.bold = True
        run.font.size = Pt(8.2)
        run.font.color.rgb = RGBColor(0x5D, 0x3D, 0x0C)

    doc.add_heading("1. Indicadores", level=1)
    kpi = doc.add_table(rows=1, cols=3)
    kpi.style = "Table Grid"
    for i, label in enumerate(("Indicador", "Valor", "Lectura")):
        cell = kpi.rows[0].cells[i]
        cell.text = ""
        run = cell.paragraphs[0].add_run(label)
        run.bold = True
        run.font.size = Pt(8)
        run.font.color.rgb = WHITE
        _shade(cell, "18262E")
    for item in report.kpis:
        cells = kpi.add_row().cells
        for cell, text in zip(cells, (item["label"], str(item["value"]), item.get("hint", ""))):
            cell.text = ""
            run = cell.paragraphs[0].add_run(text)
            run.font.size = Pt(8)

    section_no = 2
    for block in report.tables:
        doc.add_heading(f"Tabla {block.number}. {block.title}", level=1)
        _table(doc, block)
        cap = doc.add_paragraph(f"Fuente: {block.source}")
        for r in cap.runs:
            r.font.size = Pt(7.4)
            r.font.color.rgb = INK2
        _interpretation(doc, block.interpretation)
        section_no += 1

    for block in report.figures:
        doc.add_heading(f"Figura {block.number}. {block.title}", level=1)
        doc.add_picture(io.BytesIO(block.png), width=Cm(16.2))
        cap = doc.add_paragraph(f"Fuente: {block.source}")
        for r in cap.runs:
            r.font.size = Pt(7.4)
            r.font.color.rgb = INK2
        _interpretation(doc, block.interpretation)
        section_no += 1

    if report.notes:
        doc.add_heading("Notas y limitaciones", level=1)
        for note in report.notes:
            p = doc.add_paragraph(note, style="List Bullet")
            for r in p.runs:
                r.font.size = Pt(8.2)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = footer.add_run(f"PRJ-15 · {report.title} · ")
    run.font.size = Pt(7)
    run.font.color.rgb = INK2
    _field(footer, "PAGE")

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
