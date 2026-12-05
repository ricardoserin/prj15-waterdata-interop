/** Exportación uniforme a Excel de cualquier tabla visible, incluida su explicación. */
import type { Interpretation } from "../api/types";
import { api } from "../api/client";
import { slug } from "./exportFigure";

export interface ExcelColumn {
  key: string;
  label: string;
  unit?: string;
  kind?: "text" | "number" | "integer" | "percent" | "datetime";
  decimals?: number;
}

export type ExcelCell = string | number | boolean | null | undefined;

export interface ExcelExportSpec {
  title: string;
  label: string;
  columns: ExcelColumn[];
  rows: Record<string, ExcelCell>[];
  source: string;
  interpretation: Interpretation | null | undefined;
  synthetic?: boolean;
  notes?: string[];
  readingGuide?: string[];
}

/** Solo las filas efectivamente presentadas; conserva números y porcentajes como valores Excel. */
export function exportVisibleTable(spec: ExcelExportSpec): Promise<void> {
  if (!spec.interpretation) throw new Error("La interpretación aún no está disponible. Espere a que termine la carga.");
  return api.download("/api/export/table.xlsx", `${slug(spec.label)}_${slug(spec.title)}.xlsx`, {
    method: "POST",
    body: {
      title: spec.title,
      figure_label: spec.label,
      columns: spec.columns,
      rows: spec.rows.map((row) =>
        Object.fromEntries(spec.columns.map((column) => [column.key, row[column.key] ?? null])),
      ),
      source: spec.source,
      notes: spec.notes ?? [],
      reading_guide: spec.readingGuide ?? [],
      interpretation: spec.interpretation,
      synthetic: !!spec.synthetic,
    },
  });
}
