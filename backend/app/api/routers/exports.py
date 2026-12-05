"""Exportación directa de tablas mostradas en pantalla a Excel (requisito §7: tablas exportables).

La UI envía exactamente lo que muestra (columnas, unidades, filas, fuente, notas e interpretación) y el
servidor arma un .xlsx con encabezados descriptivos, formato numérico consistente e interpretación al pie.
Los reportes completos PDF/DOCX/XLSX llegan en H5 (M11).
"""

import io
import re
import unicodedata
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field

from app.api.deps import Authenticated, audited
from app.schemas.common import Interpretation
from app.services.audit import AuditInfo

router = APIRouter(prefix="/export", tags=["M11 · Exportación"])

Cell = str | float | int | bool | None


class ColumnSpec(BaseModel):
    key: str = Field(max_length=64)
    label: str = Field(max_length=120)
    unit: str | None = Field(default=None, max_length=40)
    kind: Literal["text", "number", "integer", "percent", "datetime"] = "text"
    decimals: int = Field(default=2, ge=0, le=8)


class TableExport(BaseModel):
    title: str = Field(max_length=200)
    figure_label: str | None = Field(default=None, max_length=40)
    columns: list[ColumnSpec] = Field(min_length=1, max_length=60)
    rows: list[dict[str, Cell]] = Field(max_length=50_000)
    source: str = Field(max_length=500)
    notes: list[str] = Field(default_factory=list, max_length=20)
    reading_guide: list[str] = Field(default_factory=list, max_length=20)
    interpretation: Interpretation | None = None
    synthetic: bool = False


_HEADER_FILL = PatternFill("solid", fgColor="18262E")
_SYN_FILL = PatternFill("lightUp", fgColor="A86F16", bgColor="FFF7E6")
_THIN = Side(style="thin", color="D5DBD6")


def _fmt(col: ColumnSpec) -> str:
    if col.kind == "integer":
        return "#,##0"
    if col.kind == "percent":
        return "0." + "0" * max(col.decimals, 1) + "%"
    if col.kind == "number":
        return "#,##0" + ("." + "0" * col.decimals if col.decimals else "")
    if col.kind == "datetime":
        return "yyyy-mm-dd hh:mm"
    return "@"


def _safe_text(value: str) -> str:
    # Evita la ejecución de fórmulas al exportar valores procedentes de la BD o del usuario.
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value


def _value(col: ColumnSpec, v: Cell):
    if isinstance(v, str) and col.kind != "datetime":
        return _safe_text(v)
    if v is None:
        return None
    if col.kind == "datetime" and isinstance(v, str):
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(UTC).replace(tzinfo=None)
        except ValueError:
            return _safe_text(v)
    return v


def build_workbook(spec: TableExport, generated_by: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Datos"
    title = f"{spec.figure_label}. {spec.title}" if spec.figure_label else spec.title
    ws["A1"] = _safe_text(title)
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = _safe_text(f"Fuente: {spec.source}")
    ws["A3"] = f"Generado: {datetime.now(UTC):%Y-%m-%d %H:%M} UTC por {generated_by}. Fechas en UTC."
    row0 = 4
    if spec.synthetic:
        ws.cell(row=4, column=1, value="DATOS SINTÉTICOS: no representan mediciones reales ni constituyen evidencia científica.")
        ws.cell(row=4, column=1).font = Font(bold=True, color="7A4E0B")
        for c in range(1, len(spec.columns) + 1):
            ws.cell(row=4, column=c).fill = _SYN_FILL
        row0 = 5
    header = row0 + 1
    for j, col in enumerate(spec.columns, start=1):
        cell = ws.cell(row=header, column=j, value=_safe_text(f"{col.label} ({col.unit})" if col.unit else col.label))
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        width = max(len(cell.value or ""), 10)
        ws.column_dimensions[get_column_letter(j)].width = min(width + 2, 48)
    for i, row in enumerate(spec.rows, start=header + 1):
        for j, col in enumerate(spec.columns, start=1):
            cell = ws.cell(row=i, column=j, value=_value(col, row.get(col.key)))
            cell.number_format = _fmt(col)
            cell.border = Border(bottom=_THIN)
    ws.freeze_panes = ws.cell(row=header + 1, column=1)
    end = header + len(spec.rows)
    if spec.rows:
        ws.auto_filter.ref = f"A{header}:{get_column_letter(len(spec.columns))}{end}"

    r = end + 2
    lines: list[tuple[str, bool]] = []
    if spec.reading_guide:
        lines += [("Cómo leer esta tabla", True)] + [(f"• {g}", False) for g in spec.reading_guide]
    if spec.interpretation:
        it = spec.interpretation
        lines += [("Interpretación", True), (it.resumen, False)]
        lines += [(f"• {h}", False) for h in it.hallazgos]
        lines += [("Significado", True), (it.significado, False), ("Limitaciones", True)]
        lines += [(f"• {lim}", False) for lim in it.limitaciones]
    if spec.notes:
        lines += [("Notas metodológicas", True)] + [(f"• {n}", False) for n in spec.notes]
    for text, bold in lines:
        ws.cell(row=r, column=1, value=_safe_text(text)).font = Font(bold=bold, italic=not bold, color="18262E" if bold else "4A5A63")
        r += 1

    # La explicación es accesible sin desplazarse miles de filas hasta el pie de Datos.
    explain = wb.create_sheet("Interpretacion")
    explain["A1"] = _safe_text(title)
    explain["A1"].font = Font(bold=True, size=15, color="18262E")
    explain["A2"] = _safe_text(f"Fuente: {spec.source}")
    explain.column_dimensions["A"].width = 108
    erow = 4
    sections = [("Cómo leer la tabla", spec.reading_guide)]
    if spec.interpretation:
        it = spec.interpretation
        sections += [
            ("Resumen", [it.resumen]),
            ("Hallazgos", it.hallazgos),
            ("Qué significa", [it.significado]),
            ("Limitaciones y precauciones", it.limitaciones),
        ]
    if spec.notes:
        sections.append(("Notas metodológicas", spec.notes))
    if spec.synthetic:
        explain.cell(row=erow, column=1, value="DATOS SINTÉTICOS: no son evidencia científica.").font = Font(bold=True, color="7A4E0B")
        erow += 2
    for heading, paragraphs in sections:
        explain.cell(row=erow, column=1, value=heading).font = Font(bold=True, color="1F6A86", size=12)
        erow += 1
        for paragraph in paragraphs:
            c = explain.cell(row=erow, column=1, value=_safe_text(str(paragraph)))
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.font = Font(color="4A5A63")
            explain.row_dimensions[erow].height = min(90, 17 * max(1, (len(str(paragraph)) + 98) // 99))
            erow += 1
        erow += 1
    explain.freeze_panes = "A3"

    meta = wb.create_sheet("Metadatos")
    meta.append(["Campo", "Valor"])
    meta.append(["Título", _safe_text(title)])
    meta.append(["Fuente", _safe_text(spec.source)])
    meta.append(["Filas", len(spec.rows)])
    meta.append(["Datos sintéticos", "Sí" if spec.synthetic else "No"])
    meta.append(["Alcance de exportación", "Solo registros enviados desde la tabla en pantalla"])
    meta.append(["Interpretación", "Hoja Interpretacion; copia al pie de Datos"])
    meta.append(["Columnas", _safe_text("; ".join(f"{c.key}: {c.label}" + (f" [{c.unit}]" if c.unit else "") for c in spec.columns))])
    meta.column_dimensions["A"].width = 20
    meta.column_dimensions["B"].width = 100
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _filename(title: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()).strip("_")[:60] or "tabla"
    return f"{slug}.xlsx"


@router.post("/table.xlsx", summary="Exportar una tabla visible en pantalla a Excel")
def export_table(
    audit: Annotated[AuditInfo, audited("M11", "export.table_xlsx", "table")],
    current: Authenticated,
    body: TableExport,
) -> StreamingResponse:
    content = build_workbook(body, current.user.username)
    audit.resource_id = body.title[:64]
    audit.note = f"filas={len(body.rows)} sintetico={body.synthetic}"
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{_filename(body.title)}"'},
    )
