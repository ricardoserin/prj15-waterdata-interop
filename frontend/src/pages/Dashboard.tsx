import { useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CircleMarker, MapContainer, TileLayer, Tooltip } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import type { EChartsCoreOption } from "echarts/core";
import { api, saveBlob } from "../api/client";
import type { ExceedanceRow, Interpretation, MapStation, Origin, Station, SummaryKpis, Timeseries, Variable } from "../api/types";
import { Chart, CHART_THEME, type ChartHandle } from "../components/Chart";
import { Caption, Figure, type ExportAction } from "../components/Figure";
import { ErrorNote, OriginFilter, SyntheticBand } from "../components/ui";
import { composeFigureSvg, downloadSvg, slug, svgToPng } from "../lib/exportFigure";
import { createStationMapSvg } from "../lib/exportMap";
import { exportVisibleTable, type ExcelColumn } from "../lib/tableExport";
import { ExportMenu } from "../components/Figure";
import { eca, fmtDate, fmtInt, fmtNumber, fmtPct } from "../lib/format";

const BASINS = ["Moche", "Chicama", "Virú", "Jequetepeque"];
const YEARS = Array.from({ length: 11 }, (_, i) => 2016 + i);
const LOG_DEFAULT = new Set(["CTT", "TURB", "AS", "PB", "CD"]);
const SOURCE_NOTE = "Interop Ambiental, base integrada (observaciones normalizadas, umbrales ECA DS 004-2017-MINAM Cat. 3 D1)";

interface Filters {
  origin: Origin;
  basin: string;
  from: string;
  to: string;
}

function q(f: Filters) {
  return {
    origin: f.origin,
    basin: f.basin || undefined,
    from: f.from ? `${f.from}-01-01T00:00:00-05:00` : undefined,
    to: f.to ? `${Number(f.to) + 1}-01-01T00:00:00-05:00` : undefined,
  };
}

/** Rampa secuencial verde → ámbar → rojo normativo para la proporción de excedencias. */
export function rateColor(rate: number | null): string {
  if (rate === null) return "#8a979d";
  const stops: [number, [number, number, number]][] = [
    [0, [47, 125, 98]],
    [0.15, [201, 162, 39]],
    [0.4, [180, 66, 31]],
  ];
  const r = Math.min(rate, 0.4);
  for (let i = 1; i < stops.length; i++) {
    const [x1, c1] = stops[i];
    const [x0, c0] = stops[i - 1];
    if (r <= x1) {
      const t = (r - x0) / (x1 - x0);
      const c = c0.map((v, j) => Math.round(v + (c1[j] - v) * t));
      return `rgb(${c[0]},${c[1]},${c[2]})`;
    }
  }
  return "rgb(180,66,31)";
}

function chartExports(
  ref: React.RefObject<ChartHandle | null>,
  label: string,
  title: string,
  interpretation: Interpretation | undefined,
  synthetic: boolean,
  xlsx: () => Promise<void>,
): ExportAction[] {
  const compose = () => {
    const c = ref.current?.toSvg();
    if (!c) throw new Error("El gráfico aún no está listo");
    return composeFigureSvg({ label, title, chartSvg: c.svg, width: c.width, height: c.height, interpretation, source: SOURCE_NOTE, synthetic, readingGuide: label === "Figura 2" ? EXCEED_READING : TIMESERIES_READING });
  };
  const name = `${slug(label)}_${slug(title)}`;
  return [
    { label: "PNG de alta resolución (×3)", run: async () => {
      const f = compose();
      saveBlob(await svgToPng(f.svg, f.width, f.height), `${name}.png`);
    } },
    { label: "SVG vectorial", run: () => downloadSvg(compose().svg, `${name}.svg`) },
    { label: "Excel con los datos de la figura", run: xlsx },
  ];
}

function exportTable(title: string, label: string, columns: ExcelColumn[], rows: Record<string, unknown>[], interpretation: Interpretation | undefined, synthetic: boolean, notes: string[] = [], readingGuide: string[] = []) {
  return exportVisibleTable({
    title, label, columns,
    rows: rows as Record<string, string | number | boolean | null>[],
    interpretation, synthetic, notes, readingGuide, source: SOURCE_NOTE,
  });
}

const KPI_READING = [
  "Cada indicador resume el mismo universo filtrado de cuencas, periodo y origen de datos.",
  "Observaciones, estaciones y fuentes son conteos; completitud, linaje y excedencias son proporciones del conjunto correspondiente.",
  "ECA significa Estándar de Calidad Ambiental; una excedencia indica superación del límite aplicable, no identifica su causa.",
];
const MAP_READING = [
  "La posición señala las coordenadas de cada estación (WGS84); cada círculo representa una estación, no una zona afectada.",
  "El color va del verde (menor proporción fuera de ECA) al rojo (mayor proporción), y el tamaño indica cuántas mediciones hay.",
  "El borde punteado identifica estaciones sintéticas. La exportación SVG/PNG usa una cuadrícula georreferenciada y no incorpora teselas externas.",
];
const EXCEED_READING = [
  "Cada barra representa el porcentaje de mediciones que supera el ECA de un parámetro; barras más largas indican proporción mayor.",
  "Las líneas negras son intervalos de confianza del 95 %: indican incertidumbre estadística, no un umbral normativo.",
  "Las comparaciones dependen del número de observaciones y no demuestran las causas de una excedencia.",
];
const TIMESERIES_READING = [
  "Eje horizontal: meses; eje vertical: concentración o magnitud en la unidad indicada. Cada punto resume una media mensual.",
  "La franja muestra el mínimo y el máximo observados, y la línea discontinua roja marca el ECA cuando está definido.",
  "Los puntos rojizos marcan medias fuera del ECA; en escala logarítmica distancias iguales representan cambios multiplicativos.",
];

export function DashboardPage() {
  const [f, setF] = useState<Filters>({ origin: "all", basin: "", from: "", to: "" });
  const [mapVar, setMapVar] = useState("AS");
  const [tsVar, setTsVar] = useState("AS");
  const [tsStation, setTsStation] = useState("SYN-CA-MOC-01");
  const [logScale, setLogScale] = useState<boolean | null>(null);
  const exRef = useRef<ChartHandle>(null);
  const tsRef = useRef<ChartHandle>(null);
  const params = q(f);

  const summary = useQuery({ queryKey: ["summary", params], queryFn: () => api.get<{ kpis: SummaryKpis; interpretation: Interpretation }>("/api/dashboard/summary", params) });
  const variables = useQuery({ queryKey: ["variables"], queryFn: () => api.get<Variable[]>("/api/variables"), staleTime: Infinity });
  const stations = useQuery({ queryKey: ["stations"], queryFn: () => api.get<Station[]>("/api/stations"), staleTime: 60_000 });
  const exceed = useQuery({ queryKey: ["exceed", params], queryFn: () => api.get<{ rows: ExceedanceRow[]; interpretation: Interpretation }>("/api/dashboard/exceedances", params) });
  const map = useQuery({ queryKey: ["map", mapVar, params], queryFn: () => api.get<{ stations: MapStation[]; interpretation: Interpretation; variable: Variable }>("/api/dashboard/map", { variable: mapVar, ...params }) });
  const ts = useQuery({
    queryKey: ["ts", tsVar, tsStation, params],
    queryFn: () => api.get<Timeseries>("/api/dashboard/timeseries", { variable: tsVar, station: tsStation || undefined, ...params }),
  });

  const k = summary.data?.kpis;
  const synthetic = (k?.synthetic_share ?? 0) > 0;
  const regulated = (variables.data ?? []).filter((v) => v.eca_min !== null || v.eca_max !== null);
  const tsVariable = variables.data?.find((v) => v.code === tsVar);
  const tsStations = (stations.data ?? []).filter((s) => (tsVariable?.domain === "meteorologia" ? s.station_type === "meteorologica" : s.station_type === "calidad_agua"));
  const useLog = logScale ?? LOG_DEFAULT.has(tsVar);

  const exOption = useMemo<EChartsCoreOption>(() => {
    const rows = [...(exceed.data?.rows ?? [])].sort((a, b) => a.rate - b.rate);
    return {
      ...CHART_THEME,
      grid: { left: 210, right: 70, top: 16, bottom: 44 },
      tooltip: {
        trigger: "item",
        formatter: (p: { dataIndex: number }) => {
          const r = rows[p.dataIndex];
          return r ? `${r.name}<br/>${fmtPct(r.rate)} (IC 95 %: ${fmtPct(r.ci_low)}–${fmtPct(r.ci_high)})<br/>${fmtInt(r.exceedances)} de ${fmtInt(r.n)} mediciones<br/>ECA: ${eca(r.eca_min, r.eca_max, r.unit)}` : "";
        },
      },
      xAxis: { type: "value", splitNumber: 4, max: (v: { max: number }) => Math.min(1, Math.ceil((v.max + 0.02) * 10) / 10), name: "Mediciones que exceden el ECA (%)", nameLocation: "middle", nameGap: 28, axisLabel: { formatter: (v: number) => `${fmtNumber(v * 100, 0)} %` }, splitLine: { lineStyle: { color: "#e5e9e6" } } },
      yAxis: { type: "category", data: rows.map((r) => r.name), axisTick: { show: false }, axisLine: { lineStyle: { color: "#aeb8b2" } } },
      series: [
        {
          type: "bar",
          data: rows.map((r) => r.rate),
          barWidth: 14,
          itemStyle: { color: "#1f6a86", borderRadius: [0, 2, 2, 0] },
          label: { show: true, position: "right", distance: 26, formatter: (p: { value: number }) => fmtPct(p.value), color: "#18262e", fontSize: 12 },
        },
        {
          type: "custom",
          name: "IC 95 %",
          renderItem: (_: unknown, api: { value: (i: number) => number; coord: (v: [number, number]) => [number, number]; size: (v: [number, number]) => [number, number] }) => {
            const lo = api.coord([api.value(1), api.value(0)]);
            const hi = api.coord([api.value(2), api.value(0)]);
            const h = 7;
            const style = { stroke: "#18262e", lineWidth: 1.4 };
            return {
              type: "group",
              children: [
                { type: "line", shape: { x1: lo[0], y1: lo[1], x2: hi[0], y2: hi[1] }, style },
                { type: "line", shape: { x1: lo[0], y1: lo[1] - h / 2, x2: lo[0], y2: lo[1] + h / 2 }, style },
                { type: "line", shape: { x1: hi[0], y1: hi[1] - h / 2, x2: hi[0], y2: hi[1] + h / 2 }, style },
              ],
            };
          },
          encode: { x: [1, 2], y: 0 },
          data: rows.map((r, i) => [i, r.ci_low, r.ci_high]),
          z: 3,
        },
      ],
    };
  }, [exceed.data]);

  const tsOption = useMemo<EChartsCoreOption>(() => {
    const pts = ts.data?.points ?? [];
    const v = ts.data?.variable;
    const lines: { yAxis: number; name: string }[] = [];
    if (v?.eca_max != null) lines.push({ yAxis: v.eca_max, name: `ECA máx. ${fmtNumber(v.eca_max)}` });
    if (v?.eca_min != null) lines.push({ yAxis: v.eca_min, name: `ECA mín. ${fmtNumber(v.eca_min)}` });
    const floor = useLog ? Math.min(...pts.map((p) => p.min).filter((x) => x > 0), ...(lines.map((l) => l.yAxis))) : 0;
    return {
      ...CHART_THEME,
      grid: { left: 64, right: 110, top: 24, bottom: 56 },
      tooltip: {
        trigger: "axis",
        formatter: (ps: { dataIndex: number }[]) => {
          const p = pts[ps[0]?.dataIndex];
          return p ? `${p.month}<br/>Media: ${fmtNumber(p.mean)} ${v?.canonical_unit}<br/>Rango: ${fmtNumber(p.min)}–${fmtNumber(p.max)}<br/>n = ${p.n}${p.exceeds ? "<br/><b>Fuera de ECA</b>" : ""}` : "";
        },
      },
      legend: { bottom: 0, data: ["Media mensual", "Rango mín.–máx.", "Media fuera de ECA"], itemWidth: 14, itemGap: 22, textStyle: { fontSize: 12 } },
      xAxis: { type: "category", data: pts.map((p) => p.month), boundaryGap: false, axisLabel: { interval: 11, formatter: (m: string) => m.slice(0, 4) }, axisLine: { lineStyle: { color: "#aeb8b2" } } },
      yAxis: {
        type: useLog ? "log" : "value",
        min: useLog ? Math.max(floor / 2, 1e-6) : undefined,
        name: v?.canonical_unit,
        nameTextStyle: { align: "left" },
        splitLine: { lineStyle: { color: "#e5e9e6" } },
        axisLabel: { formatter: (x: number) => fmtNumber(x) },
      },
      series: [
        { name: "base", type: "line", data: pts.map((p) => p.min), lineStyle: { opacity: 0 }, stack: "band", symbol: "none", silent: true, tooltip: { show: false } },
        { name: "Rango mín.–máx.", type: "line", data: pts.map((p) => p.max - p.min), lineStyle: { opacity: 0 }, areaStyle: { color: "rgba(31,106,134,0.14)" }, stack: "band", symbol: "none", silent: true, itemStyle: { color: "rgba(31,106,134,0.3)" } },
        {
          name: "Media mensual",
          type: "line",
          data: pts.map((p) => p.mean),
          symbol: "none",
          lineStyle: { color: "#1f6a86", width: 1.8 },
          itemStyle: { color: "#1f6a86" },
          markLine: lines.length
            ? { symbol: "none", lineStyle: { color: "#b4421f", type: "dashed", width: 1.4 }, label: { formatter: "{b}", position: "end", color: "#b4421f", fontSize: 11 }, data: lines }
            : undefined,
        },
        { name: "Media fuera de ECA", type: "scatter", data: pts.map((p) => (p.exceeds ? p.mean : null)), symbolSize: 6, itemStyle: { color: "#b4421f" } },
      ],
    };
  }, [ts.data, useLog]);

  const exColumns: ExcelColumn[] = [
    { key: "name", label: "Parámetro" },
    { key: "eca", label: "Umbral ECA" },
    { key: "n", label: "Mediciones", kind: "integer" },
    { key: "exceedances", label: "Excedencias", kind: "integer" },
    { key: "rate", label: "Proporción", kind: "percent", decimals: 1 },
    { key: "ci_low", label: "IC 95 % inferior", kind: "percent", decimals: 1 },
    { key: "ci_high", label: "IC 95 % superior", kind: "percent", decimals: 1 },
  ];
  const exRows = (exceed.data?.rows ?? []).map((r) => ({ ...r, eca: eca(r.eca_min, r.eca_max, r.unit) }));

  const tsTitle = `Evolución mensual de ${tsVariable?.name ?? tsVar}${tsStation ? ` en ${tsStations.find((s) => s.code === tsStation)?.name ?? tsStation}` : " (todas las estaciones)"}`;
  const mapTitle = `Estaciones y excedencias de ${map.data?.variable.name ?? mapVar}`;

  const kpiExport = () => exportTable(
    "Indicadores de la infraestructura", "Tabla 1",
    [
      { key: "indicator", label: "Indicador" },
      { key: "value", label: "Valor", kind: "number", decimals: 4 },
      { key: "unit", label: "Unidad" },
      { key: "detail", label: "Definición y alcance" },
    ],
    k ? [
      { indicator: "Observaciones integradas", value: k.observations, unit: "registros", detail: `${fmtDate(k.period_start)} a ${fmtDate(k.period_end)}` },
      { indicator: "Estaciones con datos", value: k.stations, unit: "estaciones", detail: `De ${k.stations_total} estaciones; ${k.variables} variables` },
      { indicator: "Fuentes catalogadas", value: k.sources, unit: "fuentes", detail: `${k.sources_verified} con acceso verificado` },
      { indicator: "Completitud de metadatos", value: k.metadata_completeness, unit: "fracción (0–1)", detail: "Meta de diseño ≥ 0.90" },
      { indicator: "Cobertura de linaje", value: k.lineage_coverage, unit: "fracción (0–1)", detail: "Observaciones con versión de dataset" },
      { indicator: "Mediciones fuera de ECA", value: k.exceedance_rate, unit: "fracción (0–1)", detail: k.exceedance_ci ? `IC 95 %: ${fmtPct(k.exceedance_ci[0])}–${fmtPct(k.exceedance_ci[1])}` : "Sin intervalo disponible" },
    ] : [],
    summary.data?.interpretation, synthetic,
    ["Para indicadores expresados como fracción, multiplique por 100 para obtener el porcentaje visible."], KPI_READING,
  );

  const exportMapFigure = (kind: "png" | "svg") => {
    if (!map.data) throw new Error("El mapa aún no está disponible");
    const chart = createStationMapSvg(map.data.stations, rateColor);
    const fig = composeFigureSvg({
      label: "Figura 1", title: mapTitle, chartSvg: chart.svg,
      width: chart.width, height: chart.height,
      interpretation: map.data.interpretation, source: SOURCE_NOTE, synthetic,
      readingGuide: MAP_READING,
    });
    const filename = `${slug("Figura 1")}_${slug(mapTitle)}`;
    if (kind === "svg") return downloadSvg(fig.svg, `${filename}.svg`);
    return svgToPng(fig.svg, fig.width, fig.height, 3).then((blob) => saveBlob(blob, `${filename}.png`));
  };

  const downloadGeoJson = () => {
    const fc = {
      type: "FeatureCollection",
      name: slug(mapTitle),
      crs: { type: "name", properties: { name: "urn:ogc:def:crs:OGC:1.3:CRS84" } },
      metadata: { variable: map.data?.variable, filters: params, source: SOURCE_NOTE, interpretation: map.data?.interpretation, synthetic },
      features: (map.data?.stations ?? []).map((s) => ({
        type: "Feature",
        geometry: { type: "Point", coordinates: [s.longitude, s.latitude] },
        properties: { code: s.code, name: s.name, basin: s.basin, n: s.n, exceedance_rate: s.exceedance_rate, last_at: s.last_at, is_synthetic: s.is_synthetic },
      })),
    };
    saveBlob(new Blob([JSON.stringify(fc, null, 2)], { type: "application/geo+json" }), `${slug(mapTitle)}.geojson`);
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Panorama de cuencas</h1>
          <p className="page-head__lede">Indicadores de integración y estado de la calidad de agua frente al ECA, con los filtros aplicados a todas las figuras.</p>
        </div>
        <div className="filters">
          <OriginFilter value={f.origin} onChange={(origin) => setF({ ...f, origin })} />
          <label className="field">
            <span>Cuenca</span>
            <select value={f.basin} onChange={(e) => setF({ ...f, basin: e.target.value })}>
              <option value="">Todas</option>
              {BASINS.map((b) => (
                <option key={b}>{b}</option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Desde</span>
            <select value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })}>
              <option value="">Inicio</option>
              {YEARS.map((y) => (
                <option key={y}>{y}</option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Hasta</span>
            <select value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })}>
              <option value="">Fin</option>
              {YEARS.map((y) => (
                <option key={y}>{y}</option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <SyntheticBand share={k?.synthetic_share} />
      <ErrorNote error={summary.error ?? exceed.error ?? map.error ?? ts.error} />

      <figure className="figure" aria-label="Tabla 1. Indicadores de la infraestructura" style={{ marginTop: 0 }}>
        <div className="figure__head">
          <h2 className="figure__title">
            <span className="figure__number">Tabla 1.</span>Indicadores de la infraestructura
          </h2>
          <div className="figure__controls">
            <ExportMenu actions={[{ label: "Excel (.xlsx) con interpretación", run: kpiExport }]} />
          </div>
        </div>
        <div className="figure__body">
          <div className="ledger">
            <div className="ledger__item">
              <span className="ledger__label">Observaciones integradas</span>
              <span className="ledger__value">{k ? fmtInt(k.observations) : "…"}</span>
              <span className="ledger__note">{k ? `${fmtDate(k.period_start)} a ${fmtDate(k.period_end)}` : ""}</span>
            </div>
            <div className="ledger__item">
              <span className="ledger__label">Estaciones con datos</span>
              <span className="ledger__value">
                {k?.stations ?? "…"}
                <span className="ledger__unit">de {k?.stations_total ?? "…"}</span>
              </span>
              <span className="ledger__note">{k ? `${k.variables} variables` : ""}</span>
            </div>
            <div className="ledger__item">
              <span className="ledger__label">Fuentes catalogadas</span>
              <span className="ledger__value">{k?.sources ?? "…"}</span>
              <span className="ledger__note">{k ? `${k.sources_verified} con acceso verificado` : ""}</span>
            </div>
            <div className="ledger__item">
              <span className="ledger__label">Completitud de metadatos</span>
              <span className="ledger__value">{k ? fmtPct(k.metadata_completeness, 0) : "…"}</span>
              <span className="ledger__note">Meta de diseño ≥ 90 %</span>
            </div>
            <div className="ledger__item">
              <span className="ledger__label">Cobertura de linaje</span>
              <span className="ledger__value">{k ? fmtPct(k.lineage_coverage, 0) : "…"}</span>
              <span className="ledger__note">Observaciones con versión de dataset</span>
            </div>
            <div className={`ledger__item ${(k?.exceedance_rate ?? 0) > 0.05 ? "ledger__item--alert" : ""}`}>
              <span className="ledger__label">Mediciones fuera de ECA</span>
              <span className="ledger__value">{k ? fmtPct(k.exceedance_rate) : "…"}</span>
              <span className="ledger__note">{k?.exceedance_ci ? `IC 95 %: ${fmtPct(k.exceedance_ci[0])}–${fmtPct(k.exceedance_ci[1])}` : ""}</span>
            </div>
          </div>
        </div>
        <figcaption>
          <Caption interpretation={summary.data?.interpretation} source={SOURCE_NOTE} readingGuide={KPI_READING} />
        </figcaption>
      </figure>

      <div className="grid-2">
        <Figure
          label="Figura 1"
          title={mapTitle}
          interpretation={map.data?.interpretation}
          source={SOURCE_NOTE}
          readingGuide={MAP_READING}
          controls={
            <label className="field">
              <span>Parámetro</span>
              <select value={mapVar} onChange={(e) => setMapVar(e.target.value)}>
                {regulated.map((v) => (
                  <option key={v.code} value={v.code}>
                    {v.name}
                  </option>
                ))}
              </select>
            </label>
          }
          actions={[
            { label: "PNG de alta resolución (×3)", run: () => exportMapFigure("png") },
            { label: "SVG vectorial", run: () => exportMapFigure("svg") },
            { label: "GeoJSON (estaciones y proporciones)", run: downloadGeoJson },
            {
              label: "Excel con la tabla de estaciones",
              run: () =>
                exportTable(
                  mapTitle,
                  "Figura 1",
                  [
                    { key: "code", label: "Código" },
                    { key: "name", label: "Estación" },
                    { key: "basin", label: "Cuenca" },
                    { key: "latitude", label: "Latitud", unit: "° WGS84", kind: "number", decimals: 4 },
                    { key: "longitude", label: "Longitud", unit: "° WGS84", kind: "number", decimals: 4 },
                    { key: "n", label: "Mediciones", kind: "integer" },
                    { key: "exceedance_rate", label: "Proporción fuera de ECA", kind: "percent", decimals: 1 },
                  ],
                  (map.data?.stations ?? []) as unknown as Record<string, unknown>[],
                  map.data?.interpretation,
                  synthetic, [], MAP_READING,
                ),
            },
          ]}
        >
          <MapContainer center={[-7.85, -78.75]} zoom={8} className="map" scrollWheelZoom={false} aria-label="Mapa de estaciones">
            <TileLayer
              url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
              attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
            />
            {(map.data?.stations ?? []).map((s) => (
              <CircleMarker
                key={s.code}
                center={[s.latitude, s.longitude]}
                radius={s.n ? 6 + Math.min(Math.sqrt(s.n) / 2, 8) : 5}
                pathOptions={{ color: "#18262e", weight: 1, fillColor: rateColor(s.exceedance_rate), fillOpacity: s.n ? 0.9 : 0.35, dashArray: s.is_synthetic ? "3 2" : undefined }}
              >
                <Tooltip>
                  <strong>{s.name}</strong>
                  <br />
                  {s.basin} · n = {fmtInt(s.n)}
                  <br />
                  Fuera de ECA: {fmtPct(s.exceedance_rate)}
                </Tooltip>
              </CircleMarker>
            ))}
          </MapContainer>
          <div className="legend" aria-label="Leyenda del mapa">
            <span>
              0 %<span className="legend__ramp" />≥ 40 % de mediciones fuera de ECA
            </span>
            <span>Tamaño: número de mediciones</span>
            <span>Borde punteado: estación sintética</span>
          </div>
        </Figure>

        <Figure
          label="Figura 2"
          title="Proporción de mediciones fuera de ECA por parámetro"
          interpretation={exceed.data?.interpretation}
          source={SOURCE_NOTE}
          readingGuide={EXCEED_READING}
          actions={chartExports(exRef, "Figura 2", "Proporción de mediciones fuera de ECA por parámetro", exceed.data?.interpretation, synthetic, () =>
            exportTable("Proporción de mediciones fuera de ECA por parámetro", "Figura 2", exColumns, exRows, exceed.data?.interpretation, synthetic, ["Intervalos de confianza al 95 % por el método de Wilson."], EXCEED_READING),
          )}
        >
          <Chart ref={exRef} option={exOption} height={380} ariaLabel="Barras horizontales con la proporción de excedencias por parámetro e intervalos de confianza" />
        </Figure>
      </div>

      <Figure
        label="Figura 3"
        title={tsTitle}
        interpretation={ts.data?.interpretation}
        source={SOURCE_NOTE}
        readingGuide={TIMESERIES_READING}
        controls={
          <>
            <label className="field">
              <span>Variable</span>
              <select
                value={tsVar}
                onChange={(e) => {
                  const next = variables.data?.find((v) => v.code === e.target.value);
                  setTsVar(e.target.value);
                  setLogScale(null);
                  const cur = variables.data?.find((v) => v.code === tsVar);
                  if (next && cur && next.domain !== cur.domain) setTsStation("");
                }}
              >
                {(variables.data ?? []).map((v) => (
                  <option key={v.code} value={v.code}>
                    {v.name} ({v.canonical_unit})
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Estación</span>
              <select value={tsStation} onChange={(e) => setTsStation(e.target.value)}>
                <option value="">Todas</option>
                {tsStations.map((s) => (
                  <option key={s.code} value={s.code}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 6, minHeight: 38 }}>
              <input type="checkbox" checked={useLog} onChange={(e) => setLogScale(e.target.checked)} />
              <span>Escala logarítmica</span>
            </label>
          </>
        }
        actions={chartExports(tsRef, "Figura 3", tsTitle, ts.data?.interpretation, synthetic, () =>
          exportTable(
            tsTitle,
            "Figura 3",
            [
              { key: "month", label: "Mes" },
              { key: "mean", label: "Media", unit: ts.data?.variable.canonical_unit, kind: "number", decimals: 4 },
              { key: "min", label: "Mínimo", unit: ts.data?.variable.canonical_unit, kind: "number", decimals: 4 },
              { key: "max", label: "Máximo", unit: ts.data?.variable.canonical_unit, kind: "number", decimals: 4 },
              { key: "n", label: "Mediciones", kind: "integer" },
              { key: "exceeds", label: "Media fuera de ECA" },
            ],
            (ts.data?.points ?? []) as unknown as Record<string, unknown>[],
            ts.data?.interpretation,
            synthetic,
            ts.data?.trend ? [`Tendencia: ${ts.data.trend.method}.`] : [], TIMESERIES_READING,
          ),
        )}
      >
        <Chart ref={tsRef} option={tsOption} height={360} ariaLabel={`Serie temporal mensual de ${tsVariable?.name ?? tsVar}`} />
      </Figure>
    </>
  );
}
