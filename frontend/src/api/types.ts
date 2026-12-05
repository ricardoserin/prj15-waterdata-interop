export type Origin = "all" | "synthetic" | "real";

export interface Interpretation {
  resumen: string;
  hallazgos: string[];
  significado: string;
  limitaciones: string[];
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface RoleBrief {
  code: string;
  name: string;
  dashboard: string;
}

export interface Me {
  id: string;
  username: string;
  email: string;
  full_name: string;
  role: RoleBrief;
  permissions: string[];
  must_change_password: boolean;
  last_login_at: string | null;
}

export interface User {
  id: string;
  username: string;
  email: string;
  full_name: string;
  role: RoleBrief;
  is_active: boolean;
  must_change_password: boolean;
  locked_until: string | null;
  last_login_at: string | null;
  created_at: string;
}

export interface Permission {
  code: string;
  module: string;
  description: string;
}

export interface Role {
  id: number;
  code: string;
  name: string;
  description: string;
  dashboard: string;
  permissions: Permission[];
}

export type AccessType = "api" | "descarga" | "portal" | "servicio_ogc" | "carga_manual";
export type VerificationStatus = "pendiente" | "verificada" | "sin_acceso";

export interface Source {
  id: number;
  code: string;
  name: string;
  institution: string;
  description: string;
  url: string | null;
  access_type: AccessType;
  license: string | null;
  spatial_coverage: string | null;
  temporal_coverage: string | null;
  update_frequency: string | null;
  formats: string[];
  themes: string[];
  restrictions: string | null;
  contact: string | null;
  status: "activa" | "en_evaluacion" | "inactiva";
  verification_status: VerificationStatus;
  verification_notes: string | null;
  verified_at: string | null;
  is_synthetic: boolean;
  created_at: string;
  updated_at: string;
  metadata_completeness: number;
  dataset_count: number;
  station_count: number;
}

export interface Station {
  id: number;
  code: string;
  name: string;
  source_code: string;
  station_type: string;
  latitude: number;
  longitude: number;
  altitude_m: number | null;
  crs_original: string;
  basin: string | null;
  water_body: string | null;
  region: string | null;
  province: string | null;
  is_active: boolean;
  is_synthetic: boolean;
}

export interface Variable {
  id: number;
  code: string;
  name: string;
  domain: string;
  canonical_unit: string;
  description: string;
  valid_min: number | null;
  valid_max: number | null;
  eca_min: number | null;
  eca_max: number | null;
  eca_reference: string | null;
}

export interface Observation {
  id: number;
  station_code: string;
  variable_code: string;
  observed_at: string;
  value: number | null;
  unit: string;
  raw_value: string | null;
  raw_unit: string | null;
  quality_flag: string;
  exceeds_eca: boolean | null;
  dataset_code: string;
  dataset_version: number;
  is_synthetic: boolean;
}

export interface SummaryKpis {
  observations: number;
  stations: number;
  stations_total: number;
  variables: number;
  sources: number;
  sources_verified: number;
  datasets: number;
  period_start: string | null;
  period_end: string | null;
  synthetic_share: number;
  metadata_completeness: number | null;
  lineage_coverage: number | null;
  observations_with_eca: number;
  exceedances: number;
  exceedance_rate: number | null;
  exceedance_ci: [number, number] | null;
}

export interface VariableInfo {
  code: string;
  name: string;
  canonical_unit: string;
  eca_min: number | null;
  eca_max: number | null;
  eca_reference: string | null;
  domain: string;
}

export interface SeriesPoint {
  month: string;
  mean: number;
  min: number;
  max: number;
  n: number;
  exceeds: boolean;
  synthetic: boolean;
}

export interface Timeseries {
  variable: VariableInfo;
  points: SeriesPoint[];
  trend: { tau: number; p_value: number; slope_per_year: number; method: string } | null;
  seasonality: { max_month: string; min_month: string } | null;
  interpretation: Interpretation;
}

export interface ExceedanceRow {
  code: string;
  name: string;
  unit: string;
  eca_min: number | null;
  eca_max: number | null;
  n: number;
  exceedances: number;
  rate: number;
  ci_low: number;
  ci_high: number;
}

export interface MapStation {
  code: string;
  name: string;
  latitude: number;
  longitude: number;
  basin: string | null;
  station_type: string;
  is_synthetic: boolean;
  n: number;
  last_at: string | null;
  exceedance_rate: number | null;
}

export interface AuditEvent {
  id: number;
  event_id: string;
  started_at: string;
  finished_at: string;
  duration_ms: number;
  user_id: string | null;
  username: string | null;
  role: string | null;
  module: string;
  operation: string;
  outcome: string;
  status_code: number | null;
  http_method: string | null;
  path: string | null;
  resource_type: string | null;
  resource_id: string | null;
  request_id: string | null;
  correlation_id: string | null;
  ip: string | null;
  changes: Record<string, unknown> | null;
  error: Record<string, unknown> | null;
  note: string | null;
  hash: string;
}
