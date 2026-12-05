"""Informe PDF con ReportLab."""

from __future__ import annotations

import io

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.reports.content import Report

INK = colors.HexColor("#18262E")
INK2 = colors.HexColor("#4A5A63")
RIVER = colors.HexColor("#1F6A86")
RULE = colors.HexColor("#D5DBD6")
NORM = colors.HexColor("#B4421F")
OCHRE_BG = colors.HexColor("#FFF7E6")
WASH = colors.HexColor("#F3F7F8")


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=base["Title"], fontName="Helvetica-Bold", fontSize=22, leading=26, textColor=INK, alignment=TA_LEFT, spaceAfter=6),
        "subtitle": ParagraphStyle("s", parent=base["Normal"], fontSize=11, leading=15, textColor=INK2, spaceAfter=14),
        "h1": ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=14, leading=17, textColor=RIVER, spaceBefore=14, spaceAfter=6),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=INK, spaceBefore=10, spaceAfter=4),
        "body": ParagraphStyle("b", parent=base["Normal"], fontSize=9, leading=13, textColor=INK),
        "small": ParagraphStyle("sm", parent=base["Normal"], fontSize=7.6, leading=10, textColor=INK2),
        "interp": ParagraphStyle("i", parent=base["Normal"], fontSize=8.6, leading=12, textColor=INK),
        "bullet": ParagraphStyle("bu", parent=base["Normal"], fontSize=8.4, leading=11.6, textColor=INK, leftIndent=10, bulletIndent=2),
    }


def _interpretation(block, styles) -> list:
    data = block.interpretation or {}
    if not data:
        return []
    flow = [Paragraph("<b>Interpretación y explicabilidad</b>", styles["small"])]
    if data.get("resumen"):
        flow.append(Paragraph(data["resumen"], styles["interp"]))
    for item in data.get("hallazgos", []):
        flow.append(Paragraph(f"• {item}", styles["bullet"]))
    if data.get("significado"):
        flow.append(Paragraph(f"<b>Qué significa.</b> {data['significado']}", styles["interp"]))
    for item in data.get("limitaciones", []):
        flow.append(Paragraph(f"<i>Limitación:</i> {item}", styles["bullet"]))
    return flow


def _image(png: bytes, width: float = 17 * cm):
    from PIL import Image as PILImage

    with PILImage.open(io.BytesIO(png)) as probe:
        w, h = probe.size
    return Image(io.BytesIO(png), width=width, height=width * h / max(w, 1))


def _kpi_table(report: Report, styles):
    data = [["Indicador", "Valor", "Lectura"]]
    for kpi in report.kpis:
        data.append([Paragraph(kpi["label"], styles["body"]), Paragraph(str(kpi["value"]), styles["body"]), Paragraph(kpi.get("hint", ""), styles["small"])])
    table = Table(data, colWidths=[5.2 * cm, 4.4 * cm, 6.4 * cm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), INK),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.4, RULE),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, WASH]),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _data_table(table_block, styles):
    cell_style = ParagraphStyle("cell", fontName="Helvetica", fontSize=6.6, leading=8.0, textColor=INK)
    head_style = ParagraphStyle("hcell", parent=cell_style, fontName="Helvetica-Bold", textColor=colors.white, fontSize=6.6)

    def render_cell(col, value):
        if value is None:
            return "—"
        if col.get("percent") and isinstance(value, (int, float)):
            return f"{value * 100:.1f} %"
        if isinstance(value, float):
            return f"{value:,.{int(col.get('decimals', 2))}f}"
        return str(value)

    data = [[Paragraph(col["label"], head_style) for col in table_block.columns]]
    for row in table_block.rows:
        data.append([Paragraph(render_cell(col, row.get(col["key"])), cell_style) for col in table_block.columns])

    from reportlab.pdfbase.pdfmetrics import stringWidth

    usable = 17.0 * cm
    padding = 9.0
    floor: list[float] = []
    desired: list[float] = []
    for col in table_block.columns:
        header_w = stringWidth(col["label"], "Helvetica-Bold", 6.6)
        words = [w for r in table_block.rows for w in render_cell(col, r.get(col["key"])).split()]
        longest_word = max([stringWidth(w, "Helvetica", 6.6) for w in words] or [0])
        content_w = max([stringWidth(render_cell(col, r.get(col["key"])), "Helvetica", 6.6) for r in table_block.rows] or [0])
        floor.append(max(header_w, longest_word) + padding)
        desired.append(max(header_w, content_w) + padding)

    if sum(floor) > usable:
        widths = [usable * f / sum(floor) for f in floor]
    else:
        spare = usable - sum(floor)
        extra = [max(d - f, 0) for d, f in zip(desired, floor)]
        total_extra = sum(extra) or 1
        widths = [f + spare * e / total_extra for f, e in zip(floor, extra)]

    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), INK),
                ("GRID", (0, 0), (-1, -1), 0.35, RULE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, WASH]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _footer(report: Report):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(INK2)
        canvas.drawString(2 * cm, 1.1 * cm, f"PRJ-15 · {report.title} · {report.generated_at:%Y-%m-%d %H:%M} UTC")
        canvas.drawRightString(19 * cm, 1.1 * cm, f"Página {doc.page}")
        canvas.setStrokeColor(RULE)
        canvas.line(2 * cm, 1.5 * cm, 19 * cm, 1.5 * cm)
        canvas.restoreState()

    return draw


def render(report: Report) -> bytes:
    styles = _styles()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.9 * cm,
        title=report.title,
        author="Interop Ambiental · PRJ-15",
        subject=report.subtitle,
    )
    flow: list = [
        Spacer(1, 2.2 * cm),
        Paragraph("PRJ-15 · INTEROPERABILIDAD AMBIENTAL", styles["small"]),
        Paragraph(report.title, styles["title"]),
        Paragraph(report.subtitle, styles["subtitle"]),
        Spacer(1, 0.4 * cm),
    ]
    meta = [["Generado", report.generated_at.strftime("%Y-%m-%d %H:%M UTC")], ["Usuario", report.username]] + [["Filtro", f] for f in report.filters]
    meta_table = Table(meta, colWidths=[2.6 * cm, 14.4 * cm])
    meta_table.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8), ("TEXTCOLOR", (0, 0), (0, -1), RIVER), ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    flow.append(meta_table)
    flow.append(Spacer(1, 0.5 * cm))
    if report.banner:
        banner = Table([[Paragraph(report.banner, ParagraphStyle("banner", fontName="Helvetica-Bold", fontSize=8.4, leading=11.4, textColor=colors.HexColor("#5D3D0C")))]], colWidths=[17 * cm])
        banner.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), OCHRE_BG), ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#E2C891")), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        flow.append(banner)
    flow.append(Spacer(1, 0.7 * cm))
    flow.append(Paragraph("Contenido", styles["h2"]))
    flow.append(
        Paragraph(
            f"{len(report.kpis)} indicadores · {len(report.tables)} tablas · {len(report.figures)} figuras · "
            "cada una con su interpretación y sus limitaciones.",
            styles["small"],
        )
    )
    for table in report.tables:
        flow.append(Paragraph(f"• Tabla {table.number}. {table.title}", styles["bullet"]))
    for figure in report.figures:
        flow.append(Paragraph(f"• Figura {figure.number}. {figure.title}", styles["bullet"]))
    flow.append(PageBreak())

    flow.append(Paragraph("1. Indicadores", styles["h1"]))
    flow.append(_kpi_table(report, styles))
    flow.append(Spacer(1, 0.3 * cm))
    if report.banner:
        flow.append(Paragraph(report.banner, styles["small"]))

    section = 2
    for table in report.tables:
        block = [Paragraph(f"Tabla {table.number}. {table.title}", styles["h1"]),
                 _data_table(table, styles),
                 Spacer(1, 0.15 * cm),
                 Paragraph(f"Fuente: {table.source}", styles["small"]),
                 Spacer(1, 0.15 * cm)]
        block += _interpretation(table, styles)
        flow.append(KeepTogether(block))
        section += 1

    for figure in report.figures:
        image = _image(figure.png)
        block = [Paragraph(f"Figura {figure.number}. {figure.title}", styles["h1"]), image,
                 Paragraph(f"Fuente: {figure.source}", styles["small"]), Spacer(1, 0.15 * cm)]
        block += _interpretation(figure, styles)
        flow.append(KeepTogether(block))
        section += 1

    if report.notes:
        flow.append(Paragraph("Notas y limitaciones", styles["h1"]))
        for note in report.notes:
            flow.append(Paragraph(f"• {note}", styles["bullet"]))

    doc.build(flow, onFirstPage=_footer(report), onLaterPages=_footer(report))
    return buffer.getvalue()
