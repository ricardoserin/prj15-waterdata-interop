import { useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Interpretation, Observation, Origin, Page, Station, Variable } from "../api/types";
import { DataTable, Pager, type Column } from "../components/DataTable";
import { Badge, ErrorNote, OriginFilter, SyntheticBand } from "../components/ui";
import { eca, fmtInt, fmtPct } from "../lib/format";

const LIMIT = 50;

export function observationsInterpretation(page: Page<Observation> | undefined, variable: Variable | undefined): Interpretation | null {
  if (!page) return null;
  if (page.total === 0) {
    return { resumen: "No hay observaciones para los filtros aplicados.", hallazgos: [], significado: "Amplíe el periodo, cambie la estación o el origen de datos.", limitaciones: [] };
  }
  const rows = page.items;
  const withEca = rows.filter((r) => r.exceeds_eca !== null);
  const exc = withEca.filter((r) => r.exceeds_eca).length;
  const synthetic = rows.some((r) => r.is_synthetic);
  const hall = [`Esta página muestra ${rows.length} de ${fmtInt(page.total)} observaciones, ordenadas de la más reciente a la más antigua.`];
  if (withEca.length) hall.push(`${exc} de ${withEca.length} valores de esta página están fuera del ECA (${fmtPct(exc / withEca.length)}).`);
  hall.push("Cada fila conserva el valor y la unidad originales junto al valor normalizado, y la versión del dataset de procedencia.");
  const lim = [
    "La proporción de esta página no representa el total; use la Figura 2 del panorama para la proporción global con intervalo de confianza.",
    "El indicador de calidad «sin revisar» indica que aún no se aplicaron las reglas del módulo de control de calidad (H2).",
  ];
  if (synthetic) lim.unshift("Incluye datos SINTÉTICOS generados para demostración: no constituyen evidencia científica.");
  return {
    resumen: `Observaciones normalizadas${variable ? ` de ${variable.name} (${variable.canonical_unit}; ECA ${eca(variable.eca_min, variable.eca_max, variable.canonical_unit)})` : ""}.`,
    hallazgos: hall,
    significado: "Permite rastrear cualquier valor usado en figuras o modelos hasta su dataset y versión de origen.",
    limitaciones: lim,
  };
}

const QUALITY_LABEL: Record<string, string> = { unchecked: "Sin revisar", valid: "Válido", suspect: "Sospechoso", invalid: "Inválido" };

export function ObservationsPage() {
  const [variable, setVariable] = useState("AS");
  const [station, setStation] = useState("");
  const [origin, setOrigin] = useState<Origin>("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [offset, setOffset] = useState(0);
  const variables = useQuery({ queryKey: ["variables"], queryFn: () => api.get<Variable[]>("/api/variables"), staleTime: Infinity });
  const stations = useQuery({ queryKey: ["stations"], queryFn: () => api.get<Station[]>("/api/stations") });
  const query = {
    variable: variable || undefined,
    station: station || undefined,
    origin,
    from: from ? `${from}T00:00:00-05:00` : undefined,
    to: to ? `${to}T23:59:59-05:00` : undefined,
    limit: LIMIT,
    offset,
  };
  const obs = useQuery({ queryKey: ["observations", query], queryFn: () => api.get<Page<Observation>>("/api/observations", query), placeholderData: keepPreviousData });
  const v = variables.data?.find((x) => x.code === variable);
  const interpretation = useMemo(() => observationsInterpretation(obs.data, v), [obs.data, v]);
  const reset = () => setOffset(0);

  const columns: Column<Observation>[] = [
    { key: "observed_at", label: "Fecha y hora", kind: "datetime" },
    { key: "station_code", label: "Estación" },
    { key: "variable_code", label: "Variable" },
    { key: "value", label: "Valor normalizado", kind: "number", value: (o) => o.value },
    { key: "unit", label: "Unidad" },
    { key: "raw_value", label: "Valor original" },
    { key: "raw_unit", label: "Unidad original" },
    { key: "exceeds_eca", label: "ECA", value: (o) => (o.exceeds_eca === null ? "sin umbral" : o.exceeds_eca ? "fuera" : "cumple"), render: (o) => (o.exceeds_eca === null ? "—" : o.exceeds_eca ? <Badge tone="bad">Fuera</Badge> : <Badge tone="ok">Cumple</Badge>) },
    { key: "quality_flag", label: "Calidad", value: (o) => QUALITY_LABEL[o.quality_flag] ?? o.quality_flag },
    { key: "dataset_code", label: "Dataset · versión", value: (o) => `${o.dataset_code} v${o.dataset_version}` },
    { key: "is_synthetic", label: "Origen", value: (o) => (o.is_synthetic ? "sintético" : "real"), render: (o) => (o.is_synthetic ? <span className="tag-synthetic">Sintético</span> : "Real") },
  ];

  const stationOptions = (stations.data ?? []).filter((s) => !v || (v.domain === "meteorologia" ? s.station_type === "meteorologica" : s.station_type === "calidad_agua"));

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Observaciones</h1>
          <p className="page-head__lede">Valores normalizados a unidades canónicas, con el dato original y su procedencia.</p>
        </div>
        <div className="filters">
          <OriginFilter value={origin} onChange={(o) => { setOrigin(o); reset(); }} />
          <label className="field">
            <span>Variable</span>
            <select value={variable} onChange={(e) => { setVariable(e.target.value); setStation(""); reset(); }}>
              <option value="">Todas</option>
              {(variables.data ?? []).map((x) => (
                <option key={x.code} value={x.code}>
                  {x.name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Estación</span>
            <select value={station} onChange={(e) => { setStation(e.target.value); reset(); }}>
              <option value="">Todas</option>
              {stationOptions.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.code}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Desde</span>
            <input type="date" value={from} onChange={(e) => { setFrom(e.target.value); reset(); }} />
          </label>
          <label className="field">
            <span>Hasta</span>
            <input type="date" value={to} onChange={(e) => { setTo(e.target.value); reset(); }} />
          </label>
        </div>
      </div>
      <SyntheticBand share={obs.data?.items.some((o) => o.is_synthetic) ? (obs.data.items.every((o) => o.is_synthetic) ? 1 : 0.5) : 0} />
      <ErrorNote error={obs.error} />
      <DataTable
        label="Tabla 1"
        title={`Observaciones${v ? ` de ${v.name}` : ""}`}
        columns={columns}
        rows={obs.data?.items ?? []}
        rowKey={(o) => o.id}
        interpretation={interpretation}
        source="Interop Ambiental, observaciones normalizadas (M04)"
        synthetic={obs.data?.items.some((o) => o.is_synthetic)}
        loading={obs.isLoading}
        notes={["Fechas en hora de Lima en pantalla; en UTC en la exportación. La exportación incluye solo la página visible."]}
        footer={obs.data && <Pager total={obs.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />}
      />
    </>
  );
}
