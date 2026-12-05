const LOCALE = "es-PE";
const TZ = "America/Lima";

export function fmtNumber(x: number | null | undefined, decimals?: number): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "s/d";
  const d = decimals ?? autoDecimals(x);
  return new Intl.NumberFormat(LOCALE, { minimumFractionDigits: d, maximumFractionDigits: d }).format(x);
}

export function autoDecimals(x: number): number {
  const a = Math.abs(x);
  if (a >= 100) return 0;
  if (a >= 1) return 2;
  if (a === 0) return 0;
  return 4;
}

export function fmtInt(x: number | null | undefined): string {
  return fmtNumber(x, 0);
}

export function fmtPct(x: number | null | undefined, decimals = 1): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "s/d";
  return `${fmtNumber(x * 100, decimals)} %`;
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "s/d";
  return new Intl.DateTimeFormat(LOCALE, { timeZone: TZ, day: "2-digit", month: "2-digit", year: "numeric" }).format(new Date(iso));
}

export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "s/d";
  return new Intl.DateTimeFormat(LOCALE, {
    timeZone: TZ,
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).format(new Date(iso));
}

export function fmtMonth(iso: string | null | undefined): string {
  if (!iso) return "s/d";
  return new Intl.DateTimeFormat(LOCALE, { timeZone: TZ, month: "short", year: "numeric" }).format(new Date(iso));
}

export function eca(min: number | null, max: number | null, unit: string): string {
  if (min !== null && max !== null) return `${fmtNumber(min)}–${fmtNumber(max)} ${unit}`;
  if (min !== null) return `≥ ${fmtNumber(min)} ${unit}`;
  if (max !== null) return `≤ ${fmtNumber(max)} ${unit}`;
  return "sin umbral";
}

export const ACCESS_LABEL: Record<string, string> = {
  api: "API",
  descarga: "Descarga de archivos",
  portal: "Portal web",
  servicio_ogc: "Servicio OGC",
  carga_manual: "Carga manual",
};

export const VERIFICATION_LABEL: Record<string, string> = {
  pendiente: "Pendiente",
  verificada: "Verificada",
  sin_acceso: "Sin acceso",
};

export const STATUS_LABEL: Record<string, string> = {
  activa: "Activa",
  en_evaluacion: "En evaluación",
  inactiva: "Inactiva",
};

export const OUTCOME_LABEL: Record<string, string> = {
  success: "Correcto",
  failure: "Fallido",
  denied: "Denegado",
};
