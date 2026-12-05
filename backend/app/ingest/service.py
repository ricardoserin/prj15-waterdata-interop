"""Servicio de carga de archivos (M03): parseo, normalización, calidad y versionado."""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ingest import normalize, parser
from app.models import Dataset, DatasetVersion, IngestBatch, Observation, Source, Station, User, Variable

MAX_FINDINGS = 500
CHUNK = 2000


class IngestError(ValueError):
    pass


class IngestDuplicate(IngestError):
    pass


@dataclass
class Options:
    station: str
    date: str
    value: str
    unit: str | None = None
    variable: str | None = None
    fixed_variable: str | None = None
    # Convenciones declaradas por fuente (corrección FON-01).
    date_format: str = "ISO8601"
    timezone: str | None = None
    decimal_separator: str = "."
    thousands_separator: str | None = None


def _options(mapping: dict) -> Options:
    missing = [k for k in ("station", "date", "value") if not mapping.get(k)]
    if missing:
        raise IngestError(f"Faltan columnas obligatorias en el mapeo: {', '.join(missing)}")
    if not mapping.get("variable") and not mapping.get("fixed_variable"):
        raise IngestError("Indique la columna de variable o una variable fija.")
    return Options(
        station=mapping["station"],
        date=mapping["date"],
        value=mapping["value"],
        unit=mapping.get("unit") or None,
        variable=mapping.get("variable") or None,
        fixed_variable=(mapping.get("fixed_variable") or "").upper() or None,
        date_format=mapping.get("date_format") or "ISO8601",
        timezone=mapping.get("timezone") or None,
        decimal_separator=mapping.get("decimal_separator") or ".",
        thousands_separator=mapping.get("thousands_separator") or None,
    )


def _finding(row: int, rule: str, message: str, severity: str = "rejected", column: str | None = None) -> dict:
    return {"row": row, "rule": rule, "severity": severity, "message": message, "column": column}


def run(
    db: Session,
    user: User,
    *,
    source_code: str,
    filename: str,
    content: bytes,
    mapping: dict,
    notes: str | None = None,
) -> IngestBatch:
    source = db.execute(select(Source).where(Source.code == source_code.upper())).scalar_one_or_none()
    if source is None:
        raise IngestError("La fuente indicada no existe en el catálogo.")

    options = _options(mapping)
    checksum = hashlib.sha256(content).hexdigest()
    dataset = db.execute(select(Dataset).where(Dataset.code == f"{source.code}-IMPORT")).scalar_one_or_none()
    if dataset is not None:
        existing = db.execute(
            select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id, DatasetVersion.checksum_sha256 == checksum)
        ).scalar_one_or_none()
        if existing is not None:
            raise IngestDuplicate(f"Este archivo ya fue cargado (versión {existing.version}). No se duplican cargas idénticas.")

    try:
        frame, file_format = parser.parse(content, filename)
    except parser.ParseError as exc:
        raise IngestError(str(exc)) from exc

    for column in (options.station, options.date, options.value, options.unit, options.variable):
        if column and column not in frame.columns:
            raise IngestError(f"La columna «{column}» no existe en el archivo.")

    batch = IngestBatch(
        created_by=user.id,
        created_by_username=user.username,
        source_id=source.id,
        dataset_id=dataset.id if dataset else None,
        file_name=filename[:255],
        file_format=file_format,
        checksum=checksum,
        rows_received=int(len(frame)),
        mapping=mapping,
        status="running",
        notes=notes,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    try:
        storage = Path(os.environ.get("STORAGE_DIR", "/data/storage")) / "ingest" / str(batch.id)
        storage.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", filename)[:120] or "archivo"
        target = storage / safe_name
        target.write_bytes(content)
        batch.stored_path = str(target)
        db.commit()
    except OSError:
        batch.notes = ((batch.notes or "") + " | No se pudo archivar el original.").strip(" |")
        db.commit()

    try:
        loaded, rejected, findings = _process(db, frame, options, source, checksum, filename, dataset, mapping, user, batch)
    except IngestError as exc:
        db.rollback()
        fresh = db.get(IngestBatch, batch.id)
        if fresh is not None:
            fresh.status = "failed"
            fresh.error = str(exc)[:2000]
            db.commit()
        raise
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        fresh = db.get(IngestBatch, batch.id)
        if fresh is not None:
            fresh.status = "failed"
            fresh.error = f"{type(exc).__name__}: {exc}"[:2000]
            db.commit()
        raise IngestError(f"Fallo al procesar el archivo: {type(exc).__name__}") from exc

    batch = db.get(IngestBatch, batch.id)
    batch.rows_loaded = loaded
    batch.rows_rejected = rejected
    batch.findings = findings[:MAX_FINDINGS]
    batch.status = "completed" if loaded else "failed"
    if not loaded:
        batch.error = "Ninguna fila válida: revise el mapeo y los hallazgos."
    db.commit()
    db.refresh(batch)
    return batch


def _process(db, frame, options: Options, source: Source, checksum: str, filename: str, dataset, mapping, user, batch):
    stations = {s.code.upper(): s for s in db.execute(select(Station)).scalars()}
    variables = {v.code.upper(): v for v in db.execute(select(Variable)).scalars()}

    now = datetime.now(UTC)
    earliest = now - timedelta(days=365 * 120)
    rows: list[dict] = []
    findings: list[dict] = []
    seen: set[tuple[int, int, datetime]] = set()
    rejected = 0

    for index, record in enumerate(frame.to_dict("records"), start=1):
        station_code = str(record.get(options.station, "") or "").strip().upper()
        if not station_code:
            findings.append(_finding(index, "estacion_vacia", "No se indicó el código de estación.", column=options.station))
            rejected += 1
            continue
        station = stations.get(station_code)
        if station is None:
            findings.append(_finding(index, "estacion_desconocida", f"La estación «{station_code}» no está en el catálogo.", column=options.station))
            rejected += 1
            continue
        if not station.is_active:
            findings.append(_finding(index, "estacion_inactiva", f"La estación «{station_code}» está inactiva."))
            rejected += 1
            continue

        variable_code = options.fixed_variable or str(record.get(options.variable, "") or "").strip().upper()
        if not variable_code:
            findings.append(_finding(index, "variable_vacia", "No se indicó la variable de la fila.", column=options.variable))
            rejected += 1
            continue
        variable = variables.get(variable_code)
        if variable is None:
            findings.append(_finding(index, "variable_desconocida", f"La variable «{variable_code}» no está en el catálogo."))
            rejected += 1
            continue

        raw_date = record.get(options.date)
        moment = normalize.parse_date(raw_date, options.date_format, options.timezone)
        if moment is None:
            rule = "fecha_vacia" if str(raw_date or "").strip() == "" else "fecha_invalida"
            findings.append(_finding(index, rule, f"Fecha no interpretable: «{raw_date}».", column=options.date))
            rejected += 1
            continue
        if moment > now + timedelta(days=1) or moment < earliest:
            findings.append(_finding(index, "fecha_fuera_de_rango", f"Fecha fuera del rango razonable: {moment:%Y-%m-%d}."))
            rejected += 1
            continue

        raw_value = record.get(options.value)
        number = normalize.parse_number(raw_value, options.decimal_separator, options.thousands_separator)
        if number is None:
            rule = "valor_vacio" if str(raw_value or "").strip() == "" else "valor_no_numerico"
            findings.append(_finding(index, rule, f"Valor no numérico: «{raw_value}».", column=options.value))
            rejected += 1
            continue

        unit = record.get(options.unit) if options.unit else None
        require_unit = normalize.requires_unit(variable.canonical_unit)
        converted, factor, rule = normalize.convert(number, unit, variable.canonical_unit, require_unit=require_unit)
        if converted is None:
            if rule == "unidad_requerida":
                findings.append(_finding(index, "unidad_requerida", f"La unidad es obligatoria para «{variable.code}» (escala variable); se omitió."))
            else:
                findings.append(_finding(index, "unidad_incompatible", f"No se puede convertir «{unit}» a «{variable.canonical_unit}»."))
            rejected += 1
            continue

        key = (station.id, variable.id, moment)
        if key in seen:
            findings.append(_finding(index, "duplicado_en_archivo", "La combinación estación–variable–fecha se repite en el archivo."))
            rejected += 1
            continue
        seen.add(key)

        quality = "valid"
        if variable.valid_min is not None and converted < variable.valid_min:
            quality = "suspect"
            findings.append(_finding(index, "fuera_de_rango", f"{converted:g} {variable.canonical_unit} < mínimo físico {variable.valid_min:g}.", "warning"))
        if variable.valid_max is not None and converted > variable.valid_max:
            quality = "suspect"
            findings.append(_finding(index, "fuera_de_rango", f"{converted:g} {variable.canonical_unit} > máximo físico {variable.valid_max:g}.", "warning"))

        rows.append(
            {
                "__row__": index,
                "station_id": station.id,
                "variable_id": variable.id,
                "observed_at": moment,
                "value": converted,
                "raw_value": str(raw_value)[:64],
                "raw_unit": (str(unit)[:32] if unit else None),
                "quality_flag": quality,
                "is_synthetic": source.is_synthetic,
            }
        )

    if rows:
        station_ids = {r["station_id"] for r in rows}
        first = min(r["observed_at"] for r in rows)
        last = max(r["observed_at"] for r in rows)
        existing = set(
            db.execute(
                select(Observation.station_id, Observation.variable_id, Observation.observed_at).where(
                    Observation.station_id.in_(station_ids),
                    Observation.observed_at >= first,
                    Observation.observed_at <= last,
                )
            ).all()
        )
        kept = []
        for row in rows:
            key = (row["station_id"], row["variable_id"], row["observed_at"])
            if key in existing:
                rejected += 1
                findings.append(_finding(int(row.get("__row__", 0)), "ya_existe", "La observación ya existe en la base; no se duplica."))
                continue
            kept.append(row)
        rows = kept

    if not rows:
        return 0, rejected, findings

    if dataset is None:
        dataset = Dataset(
            code=f"{source.code}-IMPORT",
            title=f"Cargas de {source.name}",
            description=f"Observaciones cargadas por archivo desde {source.institution}.",
            source_id=source.id,
            origin="synthetic" if source.is_synthetic else "real",
            license=source.license,
            theme=source.themes[0] if source.themes else "calidad_agua",
            created_by=user.id,
        )
        db.add(dataset)
        db.flush()

    version_number = (db.execute(select(func.max(DatasetVersion.version)).where(DatasetVersion.dataset_id == dataset.id)).scalar() or 0) + 1
    version = DatasetVersion(
        dataset_id=dataset.id,
        version=version_number,
        checksum_sha256=checksum,
        record_count=len(rows),
        file_name=filename[:255],
        params={"mapping": mapping, "source": source.code, "format": batch.file_format},
        notes=f"Carga de {len(rows)} observaciones desde {filename}.",
        created_by=user.id,
    )
    db.add(version)
    db.flush()

    for start in range(0, len(rows), CHUNK):
        db.add_all([Observation(**{k: v for k, v in row.items() if k != "__row__"}, dataset_version_id=version.id) for row in rows[start : start + CHUNK]])
        db.flush()

    batch.dataset_id = dataset.id
    batch.version_id = version.id
    db.flush()
    return len(rows), rejected, findings
