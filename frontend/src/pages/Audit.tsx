import { useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { AuditEvent, Interpretation, Page } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { DataTable, Pager, type Column } from "../components/DataTable";
import { Badge, Drawer, ErrorNote } from "../components/ui";
import { fmtDateTime, fmtInt, OUTCOME_LABEL } from "../lib/format";

const LIMIT = 50;
const MODULES: [string, string][] = [
  ["M01", "M01 Autenticación y usuarios"],
  ["M02", "M02 Catálogo de fuentes"],
  ["M04", "M04 Datos normalizados"],
  ["M10", "M10 Dashboard"],
  ["M11", "M11 Exportación"],
  ["M12", "M12 Bitácora"],
  ["M13", "M13 Administración"],
];

interface VerifyResult {
  ok: boolean;
  checked: number;
  anchored_at_genesis: boolean;
  first_broken_id: number | null;
  detail: string;
}

export function auditInterpretation(page: Page<AuditEvent> | undefined): Interpretation | null {
  if (!page) return null;
  const rows = page.items;
  if (!rows.length) return { resumen: "No hay eventos para los filtros aplicados.", hallazgos: [], significado: "Amplíe el periodo o quite filtros.", limitaciones: [] };
  const denied = rows.filter((r) => r.outcome === "denied").length;
  const failed = rows.filter((r) => r.outcome === "failure").length;
  const users = new Set(rows.map((r) => r.username).filter(Boolean));
  const ops = rows.reduce<Record<string, number>>((a, r) => ({ ...a, [r.operation]: (a[r.operation] ?? 0) + 1 }), {});
  const top = Object.entries(ops).sort((a, b) => b[1] - a[1])[0];
  return {
    resumen: `${fmtInt(page.total)} eventos coinciden con los filtros; se muestran ${rows.length}, del más reciente al más antiguo.`,
    hallazgos: [
      `En esta página: ${denied} accesos denegados y ${failed} operaciones fallidas, realizados por ${users.size} usuarios distintos.`,
      `Operación más frecuente en la página: ${top[0]} (${top[1]} eventos).`,
    ],
    significado: "Cada evento enlaza su hash con el anterior; la verificación de integridad detecta cualquier modificación o eliminación fuera del procedimiento de retención.",
    limitaciones: [
      "Por defecto se registran escrituras, denegaciones, errores y lecturas sensibles; las consultas de lectura ordinarias no se registran salvo que AUDIT_READS=all.",
      "Las proporciones de esta página no representan todo el periodo filtrado.",
    ],
  };
}

export function AuditPage() {
  const { can } = useAuth();
  const [filters, setFilters] = useState({ from: "", to: "", username: "", module: "", outcome: "", correlation: "", operation: "" });
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<AuditEvent | null>(null);
  const query = {
    from: filters.from ? `${filters.from}T00:00:00-05:00` : undefined,
    to: filters.to ? `${filters.to}T23:59:59-05:00` : undefined,
    username: filters.username || undefined,
    module: filters.module || undefined,
    outcome: filters.outcome || undefined,
    correlation: filters.correlation || undefined,
    operation: filters.operation || undefined,
  };
  const events = useQuery({
    queryKey: ["audit", query, offset],
    queryFn: () => api.get<Page<AuditEvent>>("/api/audit/events", { ...query, limit: LIMIT, offset }),
    placeholderData: keepPreviousData,
  });
  const verify = useMutation({ mutationFn: () => api.post<VerifyResult>("/api/audit/verify") });
  const interpretation = useMemo(() => auditInterpretation(events.data), [events.data]);
  const set = (k: keyof typeof filters) => (e: { target: { value: string } }) => {
    setFilters({ ...filters, [k]: e.target.value });
    setOffset(0);
  };

  const columns: Column<AuditEvent>[] = [
    { key: "started_at", label: "Inicio", kind: "datetime" },
    { key: "username", label: "Usuario", value: (e) => e.username ?? "anónimo" },
    { key: "role", label: "Rol" },
    { key: "module", label: "Módulo" },
    { key: "operation", label: "Operación", render: (e) => <button type="button" className="row-button" onClick={() => setSelected(e)}>{e.operation}</button> },
    { key: "outcome", label: "Resultado", value: (e) => OUTCOME_LABEL[e.outcome] ?? e.outcome, render: (e) => <Badge tone={e.outcome === "success" ? "ok" : e.outcome === "denied" ? "warn" : "bad"}>{OUTCOME_LABEL[e.outcome] ?? e.outcome}</Badge> },
    { key: "status_code", label: "HTTP", kind: "integer" },
    { key: "resource", label: "Recurso", value: (e) => (e.resource_type ? `${e.resource_type}${e.resource_id ? ` ${e.resource_id}` : ""}` : null) },
    { key: "duration_ms", label: "Duración", unit: "ms", kind: "integer" },
    { key: "correlation_id", label: "Correlación", value: (e) => e.correlation_id?.slice(0, 12) ?? null },
  ];

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Bitácora</h1>
          <p className="page-head__lede">Registro inalterable de accesos y operaciones de usuarios y procesos.</p>
        </div>
        <div className="filters">
          {can("audit:verify") && (
            <button type="button" className="btn btn--secondary" onClick={() => verify.mutate()} disabled={verify.isPending}>
              {verify.isPending ? "Verificando…" : "Verificar integridad"}
            </button>
          )}
          {can("audit:export") && (
            <button type="button" className="btn btn--secondary" onClick={() => api.download("/api/audit/events/export.csv", "bitacora.csv", { query })}>
              Exportar bitácora filtrada (CSV)
            </button>
          )}
        </div>
      </div>
      {verify.data && (
        <div className={`alert ${verify.data.ok ? "alert--ok" : "alert--error"}`} role="status">
          {verify.data.ok
            ? `Cadena íntegra: ${fmtInt(verify.data.checked)} eventos verificados${verify.data.anchored_at_genesis ? " desde el primer registro." : " desde el ancla posterior a la última depuración por retención."}`
            : `Integridad comprometida en el evento ${verify.data.first_broken_id}: ${verify.data.detail}.`}
        </div>
      )}
      <ErrorNote error={verify.error ?? events.error} />
      <div className="filters" style={{ marginBottom: 8 }}>
        <label className="field">
          <span>Desde</span>
          <input type="date" value={filters.from} onChange={set("from")} />
        </label>
        <label className="field">
          <span>Hasta</span>
          <input type="date" value={filters.to} onChange={set("to")} />
        </label>
        <label className="field">
          <span>Usuario</span>
          <input value={filters.username} onChange={set("username")} />
        </label>
        <label className="field">
          <span>Módulo</span>
          <select value={filters.module} onChange={set("module")}>
            <option value="">Todos</option>
            {MODULES.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Operación</span>
          <input value={filters.operation} onChange={set("operation")} placeholder="p. ej. auth.login" />
        </label>
        <label className="field">
          <span>Resultado</span>
          <select value={filters.outcome} onChange={set("outcome")}>
            <option value="">Todos</option>
            {Object.entries(OUTCOME_LABEL).map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Solicitud o correlación</span>
          <input value={filters.correlation} onChange={set("correlation")} />
        </label>
      </div>
      <DataTable
        label="Tabla 1"
        title="Eventos de la bitácora"
        columns={columns}
        rows={events.data?.items ?? []}
        rowKey={(e) => e.id}
        selectedKey={selected?.id}
        onRowClick={setSelected}
        interpretation={interpretation}
        source="Interop Ambiental, bitácora de auditoría (M12)"
        loading={events.isLoading}
        notes={["Fechas en hora de Lima. La exportación a Excel incluye la página visible; la exportación CSV incluye todo el filtro (hasta 100 000 eventos)."]}
        footer={events.data && <Pager total={events.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />}
      />
      {selected && (
        <Drawer title={selected.operation} subtitle={`Evento ${selected.id} · ${fmtDateTime(selected.started_at)}`} onClose={() => setSelected(null)}>
          <dl className="kv">
            <dt>Identificador</dt>
            <dd>{selected.event_id}</dd>
            <dt>Inicio · fin</dt>
            <dd>
              {fmtDateTime(selected.started_at)} · {fmtDateTime(selected.finished_at)} ({selected.duration_ms} ms)
            </dd>
            <dt>Usuario y rol</dt>
            <dd>
              {selected.username ?? "anónimo"} ({selected.role ?? "sin rol"})
            </dd>
            <dt>Módulo</dt>
            <dd>{selected.module}</dd>
            <dt>Resultado</dt>
            <dd>
              {OUTCOME_LABEL[selected.outcome] ?? selected.outcome} · HTTP {selected.status_code ?? "—"}
            </dd>
            <dt>Solicitud</dt>
            <dd>
              {selected.http_method} {selected.path}
            </dd>
            <dt>Recurso</dt>
            <dd>
              {selected.resource_type ?? "—"} {selected.resource_id}
            </dd>
            <dt>Request ID</dt>
            <dd>{selected.request_id}</dd>
            <dt>Correlación</dt>
            <dd>{selected.correlation_id}</dd>
            <dt>IP</dt>
            <dd>{selected.ip ?? "—"}</dd>
            <dt>Nota</dt>
            <dd>{selected.note ?? "—"}</dd>
            <dt>Hash</dt>
            <dd style={{ fontSize: "var(--fs-xs)" }}>{selected.hash}</dd>
          </dl>
          {selected.changes && (
            <>
              <h3 style={{ margin: "20px 0 8px" }}>Cambios</h3>
              <pre className="json">{JSON.stringify(selected.changes, null, 2)}</pre>
            </>
          )}
          {selected.error && (
            <>
              <h3 style={{ margin: "20px 0 8px" }}>Error</h3>
              <pre className="json">{JSON.stringify(selected.error, null, 2)}</pre>
            </>
          )}
        </Drawer>
      )}
    </>
  );
}
