import { useMemo, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { AccessType, Interpretation, Page, Source } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { DataTable, type Column } from "../components/DataTable";
import { Badge, Drawer, ErrorNote, Meter } from "../components/ui";
import { ACCESS_LABEL, fmtDateTime, fmtPct, STATUS_LABEL, VERIFICATION_LABEL } from "../lib/format";

const SOURCE_NOTE = "Interop Ambiental, catálogo de fuentes (M02)";

export function sourcesInterpretation(rows: Source[]): Interpretation | null {
  if (!rows.length) return { resumen: "No hay fuentes para los filtros aplicados.", hallazgos: [], significado: "Ajuste la búsqueda o registre una fuente nueva.", limitaciones: [] };
  const verified = rows.filter((r) => r.verification_status === "verificada").length;
  const mean = rows.reduce((a, r) => a + r.metadata_completeness, 0) / rows.length;
  const lowest = [...rows].sort((a, b) => a.metadata_completeness - b.metadata_completeness)[0];
  const noLicense = rows.filter((r) => !r.license).map((r) => r.code);
  const hall = [
    `${verified} de ${rows.length} fuentes tienen el acceso verificado; el resto está pendiente o sin acceso.`,
    `Completitud media de metadatos: ${fmtPct(mean)}. La ficha menos completa es ${lowest.code} (${fmtPct(lowest.metadata_completeness)}).`,
  ];
  if (noLicense.length) hall.push(`Sin licencia documentada: ${noLicense.join(", ")}. No deben redistribuirse datos de estas fuentes hasta confirmarla.`);
  return {
    resumen: `Se listan ${rows.length} fuentes institucionales con su tipo de acceso, estado de verificación y completitud de metadatos.`,
    hallazgos: hall,
    significado: "La completitud de metadatos es uno de los indicadores de la infraestructura: una ficha incompleta dificulta reproducir cualquier análisis que use esa fuente.",
    limitaciones: [
      "La completitud cuenta campos llenos, no verifica que su contenido sea correcto.",
      "Las fichas iniciales se redactaron sin verificar el acceso real; la verificación corresponde a la Fase II (H2).",
    ],
  };
}

const EMPTY: Partial<Source> = { access_type: "portal", status: "en_evaluacion", verification_status: "pendiente", formats: [], themes: [] };

function SourceForm({ initial, onDone }: { initial: Partial<Source> | null; onDone: () => void }) {
  const qc = useQueryClient();
  const creating = !initial?.id;
  const [form, setForm] = useState<Partial<Source>>(initial ?? EMPTY);
  const [formats, setFormats] = useState((initial?.formats ?? []).join(", "));
  const [themes, setThemes] = useState((initial?.themes ?? []).join(", "));
  const save = useMutation({
    mutationFn: async () => {
      const body: Record<string, unknown> = { ...form, formats: splitList(formats), themes: splitList(themes) };
      for (const k of ["id", "created_at", "updated_at", "verified_at", "metadata_completeness", "dataset_count", "station_count", "is_synthetic"]) delete body[k];
      for (const k of Object.keys(body)) if (body[k] === "") body[k] = null;
      if (creating) return api.post<Source>("/api/sources", body);
      delete body.code;
      return api.patch<Source>(`/api/sources/${initial!.id}`, body);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources"] });
      qc.invalidateQueries({ queryKey: ["summary"] });
      onDone();
    },
  });
  const set = (k: keyof Source) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  return (
    <form id="source-form" onSubmit={submit}>
      <ErrorNote error={save.error} />
      <div className="form-grid">
        <label className="field">
          <span>Código</span>
          <input value={form.code ?? ""} onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })} disabled={!creating} required pattern="[A-Z0-9_\-]+" />
          <small>Mayúsculas, dígitos, guion o guion bajo.</small>
        </label>
        <label className="field">
          <span>Tipo de acceso</span>
          <select value={form.access_type} onChange={(e) => setForm({ ...form, access_type: e.target.value as AccessType })}>
            {Object.entries(ACCESS_LABEL).map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <label className="field field--wide">
          <span>Nombre</span>
          <input value={form.name ?? ""} onChange={set("name")} required minLength={3} />
        </label>
        <label className="field field--wide">
          <span>Institución</span>
          <input value={form.institution ?? ""} onChange={set("institution")} required minLength={2} />
        </label>
        <label className="field field--wide">
          <span>Descripción</span>
          <textarea value={form.description ?? ""} onChange={set("description")} />
        </label>
        <label className="field field--wide">
          <span>URL</span>
          <input type="url" value={form.url ?? ""} onChange={set("url")} placeholder="https://" />
        </label>
        <label className="field">
          <span>Licencia</span>
          <input value={form.license ?? ""} onChange={set("license")} />
        </label>
        <label className="field">
          <span>Frecuencia de actualización</span>
          <input value={form.update_frequency ?? ""} onChange={set("update_frequency")} />
        </label>
        <label className="field">
          <span>Cobertura espacial</span>
          <input value={form.spatial_coverage ?? ""} onChange={set("spatial_coverage")} />
        </label>
        <label className="field">
          <span>Cobertura temporal</span>
          <input value={form.temporal_coverage ?? ""} onChange={set("temporal_coverage")} />
        </label>
        <label className="field">
          <span>Formatos</span>
          <input value={formats} onChange={(e) => setFormats(e.target.value)} />
          <small>Separados por comas: CSV, XLSX, GeoJSON…</small>
        </label>
        <label className="field">
          <span>Temas</span>
          <input value={themes} onChange={(e) => setThemes(e.target.value)} />
          <small>Separados por comas.</small>
        </label>
        <label className="field field--wide">
          <span>Contacto</span>
          <input value={form.contact ?? ""} onChange={set("contact")} />
        </label>
        <label className="field field--wide">
          <span>Restricciones de uso</span>
          <textarea value={form.restrictions ?? ""} onChange={set("restrictions")} />
        </label>
        <label className="field">
          <span>Estado</span>
          <select value={form.status} onChange={set("status")}>
            {Object.entries(STATUS_LABEL).map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Verificación de acceso</span>
          <select value={form.verification_status} onChange={set("verification_status")}>
            {Object.entries(VERIFICATION_LABEL).map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <label className="field field--wide">
          <span>Notas de verificación</span>
          <textarea value={form.verification_notes ?? ""} onChange={set("verification_notes")} />
        </label>
      </div>
      <div style={{ display: "flex", gap: 12, marginTop: 20 }}>
        <button type="submit" className="btn btn--primary" disabled={save.isPending}>
          {creating ? "Registrar fuente" : "Guardar cambios"}
        </button>
        <button type="button" className="btn btn--secondary" onClick={onDone}>
          Cancelar
        </button>
      </div>
    </form>
  );
}

function splitList(s: string): string[] {
  return s
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
}

function verificationTone(v: string): "ok" | "warn" | "bad" {
  return v === "verificada" ? "ok" : v === "pendiente" ? "warn" : "bad";
}

export function SourcesPage() {
  const { can } = useAuth();
  const [q, setQ] = useState("");
  const [access, setAccess] = useState("");
  const [selected, setSelected] = useState<Source | null>(null);
  const [editing, setEditing] = useState<Partial<Source> | null | "new">(null);
  const list = useQuery({
    queryKey: ["sources", q, access],
    queryFn: () => api.get<Page<Source>>("/api/sources", { q, access_type: access, limit: 200 }),
  });
  const rows = list.data?.items ?? [];
  const interpretation = useMemo(() => (list.data ? sourcesInterpretation(rows) : null), [list.data, rows]);

  const columns: Column<Source>[] = [
    { key: "code", label: "Código", render: (s) => <button type="button" className="row-button" onClick={() => setSelected(s)}>{s.code}</button> },
    { key: "name", label: "Fuente", value: (s) => `${s.name} — ${s.institution}`, render: (s) => (<><div>{s.name}</div><div style={{ color: "var(--ink-3)" }}>{s.institution}</div></>) },
    { key: "access_type", label: "Acceso", value: (s) => ACCESS_LABEL[s.access_type] },
    { key: "formats", label: "Formatos", value: (s) => s.formats.join(", ") },
    { key: "verification_status", label: "Verificación", value: (s) => VERIFICATION_LABEL[s.verification_status], render: (s) => <Badge tone={verificationTone(s.verification_status)}>{VERIFICATION_LABEL[s.verification_status]}</Badge> },
    { key: "metadata_completeness", label: "Completitud de metadatos", kind: "percent", decimals: 0, render: (s) => <Meter value={s.metadata_completeness} /> },
    { key: "dataset_count", label: "Datasets", kind: "integer" },
    { key: "station_count", label: "Estaciones", kind: "integer" },
  ];

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Catálogo de fuentes</h1>
          <p className="page-head__lede">Instituciones que publican datos ambientales, cómo se accede a ellos y qué tan completa está su ficha.</p>
        </div>
        <div className="filters">
          <label className="field">
            <span>Buscar</span>
            <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Código, nombre, institución" />
          </label>
          <label className="field">
            <span>Acceso</span>
            <select value={access} onChange={(e) => setAccess(e.target.value)}>
              <option value="">Todos</option>
              {Object.entries(ACCESS_LABEL).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </label>
          {can("sources:write") && (
            <button type="button" className="btn btn--primary" onClick={() => setEditing("new")}>
              Registrar fuente
            </button>
          )}
        </div>
      </div>
      <ErrorNote error={list.error} />
      <DataTable
        label="Tabla 1"
        title="Fuentes institucionales registradas"
        columns={columns}
        rows={rows}
        rowKey={(s) => s.id}
        selectedKey={selected?.id}
        onRowClick={setSelected}
        interpretation={interpretation}
        source={SOURCE_NOTE}
        loading={list.isLoading}
        notes={["Completitud = campos obligatorios llenos ÷ 12 campos obligatorios de la ficha."]}
      />

      {selected && !editing && (
        <Drawer
          title={selected.name}
          subtitle={selected.institution}
          onClose={() => setSelected(null)}
          footer={
            can("sources:write") ? (
              <button type="button" className="btn btn--primary" onClick={() => setEditing(selected)}>
                Editar ficha
              </button>
            ) : undefined
          }
        >
          <dl className="kv">
            <dt>Código</dt>
            <dd>{selected.code}</dd>
            <dt>Descripción</dt>
            <dd>{selected.description || "—"}</dd>
            <dt>URL</dt>
            <dd>{selected.url ? <a href={selected.url} target="_blank" rel="noreferrer noopener">{selected.url}</a> : "—"}</dd>
            <dt>Acceso</dt>
            <dd>{ACCESS_LABEL[selected.access_type]}</dd>
            <dt>Licencia</dt>
            <dd>{selected.license ?? "Sin documentar"}</dd>
            <dt>Cobertura</dt>
            <dd>
              {selected.spatial_coverage ?? "—"} · {selected.temporal_coverage ?? "periodo sin documentar"}
            </dd>
            <dt>Actualización</dt>
            <dd>{selected.update_frequency ?? "—"}</dd>
            <dt>Formatos</dt>
            <dd>{selected.formats.join(", ") || "—"}</dd>
            <dt>Temas</dt>
            <dd>{selected.themes.join(", ") || "—"}</dd>
            <dt>Restricciones</dt>
            <dd>{selected.restrictions ?? "—"}</dd>
            <dt>Contacto</dt>
            <dd>{selected.contact ?? "—"}</dd>
            <dt>Estado</dt>
            <dd>{STATUS_LABEL[selected.status]}</dd>
            <dt>Verificación</dt>
            <dd>
              <Badge tone={verificationTone(selected.verification_status)}>{VERIFICATION_LABEL[selected.verification_status]}</Badge>{" "}
              {selected.verified_at && fmtDateTime(selected.verified_at)}
              {selected.verification_notes && <p style={{ marginTop: 6 }}>{selected.verification_notes}</p>}
            </dd>
            <dt>Completitud</dt>
            <dd>
              <Meter value={selected.metadata_completeness} />
            </dd>
            <dt>Última edición</dt>
            <dd>{fmtDateTime(selected.updated_at)}</dd>
          </dl>
        </Drawer>
      )}

      {editing && (
        <Drawer title={editing === "new" ? "Registrar fuente" : `Editar ${(editing as Source).code}`} onClose={() => setEditing(null)}>
          <SourceForm
            initial={editing === "new" ? null : (editing as Source)}
            onDone={() => {
              setEditing(null);
              setSelected(null);
            }}
          />
        </Drawer>
      )}
    </>
  );
}
