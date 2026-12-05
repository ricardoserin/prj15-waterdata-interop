import type { ReactNode } from "react";
import { saveBlob } from "../api/client";
import type { Interpretation } from "../api/types";
import { fmtDateTime, fmtInt, fmtNumber, fmtPct } from "../lib/format";
import { slug } from "../lib/exportFigure";
import { exportVisibleTable } from "../lib/tableExport";
import { Caption, ExportMenu } from "./Figure";

export type ColumnKind = "text" | "number" | "integer" | "percent" | "datetime";

export interface Column<T> {
  key: string;
  label: string;
  unit?: string;
  kind?: ColumnKind;
  decimals?: number;
  value?: (row: T) => string | number | boolean | null;
  render?: (row: T) => ReactNode;
}

interface Props<T> {
  label: string;
  title: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string | number;
  interpretation: Interpretation | null;
  source: string;
  notes?: string[];
  synthetic?: boolean;
  onRowClick?: (row: T) => void;
  selectedKey?: string | number | null;
  empty?: ReactNode;
  footer?: ReactNode;
  controls?: ReactNode;
  loading?: boolean;
  readingGuide?: string[];
}

function raw<T>(col: Column<T>, row: T) {
  if (col.value) return col.value(row);
  return (row as Record<string, unknown>)[col.key] as string | number | boolean | null;
}

function display<T>(col: Column<T>, row: T): ReactNode {
  if (col.render) return col.render(row);
  const v = raw(col, row);
  if (v === null || v === undefined) return "—";
  switch (col.kind) {
    case "number":
      return fmtNumber(v as number, col.decimals);
    case "integer":
      return fmtInt(v as number);
    case "percent":
      return fmtPct(v as number, col.decimals ?? 1);
    case "datetime":
      return fmtDateTime(v as string);
    default:
      return String(v);
  }
}

const isNumeric = (k?: ColumnKind) => k === "number" || k === "integer" || k === "percent";

function toCsv<T>(columns: Column<T>[], rows: T[]): string {
  const esc = (v: unknown) => {
    const s = v === null || v === undefined ? "" :
      typeof v === "string" && /^[\s]*[=+\-@]/.test(v) ? `'${v}` : String(v);
    return /[",\n;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const head = columns.map((c) => esc(c.unit ? `${c.label} (${c.unit})` : c.label)).join(",");
  return "﻿" + [head, ...rows.map((r) => columns.map((c) => esc(raw(c, r))).join(","))].join("\n");
}

/** Tabla con encabezados descriptivos, unidades, interpretación al pie y exportación directa a Excel/CSV. */
export function DataTable<T>(props: Props<T>) {
  const { label, title, columns, rows, rowKey, interpretation, source, notes, synthetic, onRowClick, selectedKey, empty, footer, controls, loading, readingGuide } = props;
  const guide = [
    "Cada fila corresponde a un registro; las columnas explican sus atributos y unidades.",
    ...(columns.some((c) => c.kind === "percent") ? ["Los porcentajes representan proporciones: 100 % equivale al total del grupo de referencia."] : []),
    ...(columns.some((c) => c.kind === "datetime") ? ["Los horarios aparecen en la zona local en pantalla; al exportar se indican las fechas normalizadas a UTC."] : []),
    "La descarga Excel incluye únicamente las filas mostradas en esta tabla y los filtros actuales; «—» indica dato ausente.",
    ...(readingGuide ?? []),
  ];
  const exportXlsx = () => exportVisibleTable({
    title, label,
    columns,
    rows: rows.map((r) => Object.fromEntries(columns.map((c) => [c.key, raw(c, r) ?? null]))),
    source, notes, interpretation, synthetic, readingGuide: guide,
  });
  const exportCsv = () => saveBlob(new Blob([toCsv(columns, rows)], { type: "text/csv;charset=utf-8" }), `${slug(title)}.csv`);

  return (
    <figure className="figure" aria-label={`${label}. ${title}`}>
      <div className="figure__head">
        <h2 className="figure__title">
          <span className="figure__number">{label}.</span>
          {title}
        </h2>
        <div className="figure__controls">
          {controls}
          <ExportMenu
            actions={[
              { label: "Excel (.xlsx) con notas e interpretación", run: exportXlsx },
              { label: "CSV (solo datos)", run: exportCsv },
            ]}
          />
        </div>
      </div>
      <div className="figure__body">
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                {columns.map((c) => (
                  <th key={c.key} scope="col" className={isNumeric(c.kind) ? "n" : undefined}>
                    {c.label}
                    {c.unit && <small>({c.unit})</small>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {loading && (
                <tr>
                  <td colSpan={columns.length}>
                    <span className="skeleton" style={{ display: "block", height: 18 }} aria-label="Cargando" />
                  </td>
                </tr>
              )}
              {!loading && rows.length === 0 && (
                <tr>
                  <td colSpan={columns.length} className="empty">
                    {empty ?? "No hay registros para los filtros seleccionados."}
                  </td>
                </tr>
              )}
              {!loading &&
                rows.map((r) => {
                  const k = rowKey(r);
                  return (
                    <tr
                      key={k}
                      className={selectedKey === k ? "is-selected" : undefined}
                      onClick={onRowClick ? () => onRowClick(r) : undefined}
                      style={onRowClick ? { cursor: "pointer" } : undefined}
                    >
                      {columns.map((c) => (
                        <td key={c.key} className={isNumeric(c.kind) ? "n" : undefined}>
                          {display(c, r)}
                        </td>
                      ))}
                    </tr>
                  );
                })}
            </tbody>
          </table>
        </div>
        {footer}
        {notes && notes.length > 0 && (
          <p style={{ fontSize: "var(--fs-xs)", color: "var(--ink-3)", marginTop: 8 }}>{notes.join(" ")}</p>
        )}
      </div>
      <figcaption>
        <Caption interpretation={interpretation} source={source} readingGuide={guide} />
      </figcaption>
    </figure>
  );
}

export function Pager({ total, limit, offset, onChange }: { total: number; limit: number; offset: number; onChange: (offset: number) => void }) {
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + limit, total);
  return (
    <div className="pager">
      <span className="num">
        {fmtInt(from)}–{fmtInt(to)} de {fmtInt(total)}
      </span>
      <span style={{ display: "flex", gap: 8 }}>
        <button type="button" className="btn btn--secondary btn--small" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>
          Anterior
        </button>
        <button type="button" className="btn btn--secondary btn--small" disabled={to >= total} onClick={() => onChange(offset + limit)}>
          Siguiente
        </button>
      </span>
    </div>
  );
}
