import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Interpretation } from "../api/types";

/** Pie obligatorio de toda tabla o figura: resumen, hallazgos, significado y limitaciones. */
export function Caption({ interpretation, source, readingGuide = [] }: { interpretation?: Interpretation | null; source?: string; readingGuide?: string[] }) {
  if (!interpretation) {
    return (
      <div className="caption">
        <span className="skeleton" style={{ display: "block", height: 48 }} aria-label="Cargando interpretación" />
      </div>
    );
  }
  const it = interpretation;
  return (
    <div className="caption" aria-label="Interpretación">
      <p className="caption__summary">{it.resumen}</p>
      <dl>
        {readingGuide.length > 0 && (
          <>
            <dt>Cómo leer</dt>
            <dd><ul>{readingGuide.map((guide, index) => <li key={`${index}-${guide}`}>{guide}</li>)}</ul></dd>
          </>
        )}
        {it.hallazgos.length > 0 && (
          <>
            <dt>Hallazgos</dt>
            <dd>
              <ul>
                {it.hallazgos.map((h) => (
                  <li key={h}>{h}</li>
                ))}
              </ul>
            </dd>
          </>
        )}
        <dt>Significado</dt>
        <dd>{it.significado}</dd>
        {it.limitaciones.length > 0 && (
          <>
            <dt>Limitaciones</dt>
            <dd>
              <ul>
                {it.limitaciones.map((l) => (
                  <li key={l} className={l.includes("SINTÉTICOS") ? "caption__limit--synthetic" : undefined}>
                    {l}
                  </li>
                ))}
              </ul>
            </dd>
          </>
        )}
        {source && (
          <>
            <dt>Fuente</dt>
            <dd>{source}</dd>
          </>
        )}
      </dl>
    </div>
  );
}

export interface ExportAction {
  label: string;
  run: () => void | Promise<void>;
}

export function ExportMenu({ actions, label = "Exportar" }: { actions: ExportAction[]; label?: string }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  return (
    <div className="menu" ref={ref}>
      <button type="button" className="btn btn--secondary btn--small" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)} disabled={busy}>
        {busy ? "Generando…" : label}
      </button>
      {open && (
        <ul className="menu__list" role="menu">
          {actions.map((a) => (
            <li key={a.label} role="none">
              <button
                type="button"
                role="menuitem"
                onClick={async () => {
                  setOpen(false);
                  setBusy(true);
                  setError(null);
                  try {
                    await a.run();
                  } catch (e) {
                    setError(e instanceof Error ? e.message : "No se pudo exportar");
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                {a.label}
              </button>
            </li>
          ))}
        </ul>
      )}
      {error && (
        <span role="alert" className="field__error" style={{ fontSize: "var(--fs-xs)" }}>
          {error}
        </span>
      )}
    </div>
  );
}

interface FigureProps {
  label: string;
  title: string;
  controls?: ReactNode;
  actions?: ExportAction[];
  interpretation?: Interpretation | null;
  source?: string;
  readingGuide?: string[];
  children: ReactNode;
}

export function Figure({ label, title, controls, actions, interpretation, source, readingGuide, children }: FigureProps) {
  return (
    <figure className="figure" aria-label={`${label}. ${title}`}>
      <div className="figure__head">
        <h2 className="figure__title">
          <span className="figure__number">{label}.</span>
          {title}
        </h2>
        <div className="figure__controls">
          {controls}
          {actions && actions.length > 0 && <ExportMenu actions={actions} />}
        </div>
      </div>
      <div className="figure__body">{children}</div>
      <figcaption>
        <Caption interpretation={interpretation} source={source} readingGuide={readingGuide} />
      </figcaption>
    </figure>
  );
}
