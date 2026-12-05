import { useEffect, useRef, type ReactNode } from "react";
import type { Origin } from "../api/types";

export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="field">
      <span id={`seg-${label}`}>{label}</span>
      <div className="segmented" role="group" aria-labelledby={`seg-${label}`}>
        {options.map((o) => (
          <button key={o.value} type="button" aria-pressed={value === o.value} onClick={() => onChange(o.value)}>
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

export function OriginFilter({ value, onChange }: { value: Origin; onChange: (v: Origin) => void }) {
  return (
    <Segmented
      label="Origen de datos"
      value={value}
      onChange={onChange}
      options={[
        { value: "all", label: "Todos" },
        { value: "real", label: "Reales" },
        { value: "synthetic", label: "Sintéticos" },
      ]}
    />
  );
}

export function SyntheticBand({ share }: { share: number | null | undefined }) {
  if (!share) return null;
  const all = share >= 0.999;
  return (
    <div className="synthetic-band" role="note">
      <strong>{all ? "Todos los datos mostrados son sintéticos." : "Parte de los datos mostrados son sintéticos."}</strong>{" "}
      Se generaron para demostrar el sistema: describen su funcionamiento, no el estado real de las cuencas, y no constituyen
      evidencia científica. Al cargar datos reales, use el filtro «Reales» para separarlos.
    </div>
  );
}

export function Badge({ tone, children }: { tone: "ok" | "warn" | "bad" | "neutral"; children: ReactNode }) {
  return <span className={`badge badge--${tone}`}>{children}</span>;
}

export function Meter({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  return (
    <span className="meter" title={`${pct} % de campos obligatorios completos`}>
      <span className="meter__track">
        <span className="meter__fill" style={{ width: `${pct}%` }} />
      </span>
      {pct} %
    </span>
  );
}

export function Drawer({ title, subtitle, onClose, children, footer }: { title: string; subtitle?: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      prev?.focus?.();
    };
  }, [onClose]);
  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} aria-hidden="true" />
      <div className="drawer" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={ref}>
        <div className="drawer__head">
          <div>
            <h2>{title}</h2>
            {subtitle && <div style={{ color: "var(--ink-2)", fontSize: "var(--fs-sm)", marginTop: 4 }}>{subtitle}</div>}
          </div>
          <button type="button" className="btn btn--secondary btn--small" onClick={onClose}>
            Cerrar
          </button>
        </div>
        <div className="drawer__body">{children}</div>
        {footer && <div className="drawer__foot">{footer}</div>}
      </div>
    </>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const msg = error instanceof Error ? error.message : "Ocurrió un error inesperado";
  const rid = (error as { requestId?: string | null }).requestId;
  return (
    <div className="alert alert--error" role="alert">
      {msg}
      {rid && <span style={{ display: "block", fontSize: "var(--fs-xs)", marginTop: 4 }}>Referencia de solicitud: {rid}</span>}
    </div>
  );
}

export function Forbidden() {
  return (
    <div className="panel">
      <h1>Sin acceso</h1>
      <p>Su rol no tiene permiso para este módulo. Si lo necesita, pida a un administrador que revise los permisos de su rol.</p>
    </div>
  );
}
