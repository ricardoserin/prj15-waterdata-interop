"""Servicio de alertas (M15): reglas sobre cargas, excedencias y fuentes."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Alert, AppSetting, IngestBatch, Source
from app.services import dashboard as dash

DEFAULT_THRESHOLDS = {"rejected_ratio": 0.10, "min_rows": 20, "exceedance_rate": 0.20}


def _thresholds(db: Session) -> dict:
    row = db.get(AppSetting, "alerts.thresholds")
    value = dict(DEFAULT_THRESHOLDS)
    if row and isinstance(row.value, dict):
        value.update({k: v for k, v in row.value.items() if k in DEFAULT_THRESHOLDS})
    return value


def _fingerprint(*parts: object) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:32]


def _exists(db: Session, fingerprint: str) -> bool:
    return (
        db.execute(select(Alert.id).where(Alert.fingerprint == fingerprint, Alert.status.in_(("open", "ack"))).limit(1)).first()
        is not None
    )


def _create(db: Session, *, kind: str, severity: str, title: str, message: str, fingerprint: str, resource_type: str | None, resource_id: str | None, meta: dict | None = None) -> Alert | None:
    if _exists(db, fingerprint):
        return None
    alert = Alert(
        kind=kind,
        severity=severity,
        title=title[:200],
        message=message,
        fingerprint=fingerprint,
        resource_type=resource_type,
        resource_id=resource_id,
        meta=meta or {},
    )
    db.add(alert)
    return alert


def evaluate(db: Session, username: str | None = None) -> dict:
    limits = _thresholds(db)
    now = datetime.now(UTC)
    created: list[Alert] = []

    # 1. Calidad de las cargas recientes y lotes fallidos (agrupados por archivo).
    since = now - timedelta(days=7)
    batches = db.execute(select(IngestBatch).where(IngestBatch.created_at >= since)).scalars().all()
    failed: dict[str, list] = {}
    quality: dict[str, tuple] = {}
    for batch in batches:
        if batch.status == "failed":
            failed.setdefault(batch.file_name, []).append(batch)
        elif batch.rows_received >= limits["min_rows"] and batch.rows_loaded:
            ratio = batch.rows_rejected / batch.rows_received
            if ratio >= limits["rejected_ratio"]:
                previous = quality.get(batch.file_name)
                if previous is None or ratio > previous[1]:
                    quality[batch.file_name] = (batch, ratio)

    for file_name, items in failed.items():
        latest = max(items, key=lambda b: b.created_at or now)
        alert = _create(
            db,
            kind="integration",
            severity="critical",
            title=f"Carga fallida: {file_name}",
            message=(
                f"{len(items)} lote(s) fallidos en los últimos 7 días; el más reciente no cargó ninguna fila. "
                f"{latest.error or 'Sin detalle.'}"
            ),
            fingerprint=_fingerprint("failed", file_name),
            resource_type="ingest_batch",
            resource_id=str(latest.id),
            meta={"file": file_name, "count": len(items), "batch_id": str(latest.id)},
        )
        if alert:
            created.append(alert)

    for file_name, (batch, ratio) in quality.items():
        severity = "critical" if ratio >= 0.30 else "warning"
        alert = _create(
            db,
            kind="quality",
            severity=severity,
            title=f"Rechazo alto en la carga {file_name}",
            message=(
                f"{batch.rows_rejected} de {batch.rows_received} filas rechazadas ({ratio * 100:.1f} %), "
                f"por encima del umbral de {limits['rejected_ratio'] * 100:.0f} %."
            ),
            fingerprint=_fingerprint("quality", file_name),
            resource_type="ingest_batch",
            resource_id=str(batch.id),
            meta={"batch_id": str(batch.id), "file": file_name, "ratio": round(ratio, 4), "rejected": batch.rows_rejected},
        )
        if alert:
            created.append(alert)

    # 2. Excedencias por parámetro sobre el umbral configurado.
    exceed = dash.exceedances(db, dash.Filters())
    month = now.strftime("%Y-%m")
    for row in exceed.get("rows", []):
        if row["n"] >= 50 and row["rate"] >= limits["exceedance_rate"]:
            severity = "critical" if row["rate"] >= 0.40 else "warning"
            alert = _create(
                db,
                kind="exceedance",
                severity=severity,
                title=f"{row['name']}: {row['rate'] * 100:.1f} % de excedencias",
                message=(
                    f"{row['exceedances']} de {row['n']} registros superan el ECA "
                    f"(IC 95 % {row['ci_low'] * 100:.1f}–{row['ci_high'] * 100:.1f} %)."
                ),
                fingerprint=_fingerprint("exceedance", row["code"], month),
                resource_type="variable",
                resource_id=row["code"],
                meta={"rate": row["rate"], "n": row["n"], "month": month},
            )
            if alert:
                created.append(alert)

    # 3. Fuentes sin verificación de acceso.
    pending = db.execute(select(func.count(Source.id)).where(Source.verification_status == "pendiente")).scalar_one()
    if pending:
        alert = _create(
            db,
            kind="pipeline",
            severity="info",
            title=f"{pending} fuentes sin verificar",
            message="Hay fuentes en el catálogo con verificación pendiente; revise acceso y licencia antes de usarlas en análisis publicados.",
            fingerprint=_fingerprint("sources", "pending", month),
            resource_type="catalog",
            resource_id="sources",
            meta={"pending": pending, "month": month},
        )
        if alert:
            created.append(alert)

    db.commit()
    for alert in created:
        db.refresh(alert)
    return {
        "created": len(created),
        "alerts": [_out(a) for a in created],
        "thresholds": limits,
        "evaluated_at": now.isoformat(),
        "username": username,
    }


def _out(alert: Alert) -> dict:
    return {
        "id": str(alert.id),
        "created_at": alert.created_at.isoformat() if alert.created_at else None,
        "kind": alert.kind,
        "severity": alert.severity,
        "status": alert.status,
        "title": alert.title,
        "message": alert.message,
        "resource_type": alert.resource_type,
        "resource_id": alert.resource_id,
        "meta": alert.meta,
        "acknowledged_at": alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
        "acknowledged_by": alert.acknowledged_by,
        "closed_at": alert.closed_at.isoformat() if alert.closed_at else None,
        "closed_by": alert.closed_by,
        "closed_note": alert.closed_note,
    }


def acknowledge(db: Session, alert: Alert, username: str) -> Alert:
    if alert.status != "open":
        raise ValueError("Solo se reconocen alertas abiertas.")
    alert.status = "ack"
    alert.acknowledged_at = datetime.now(UTC)
    alert.acknowledged_by = username
    db.commit()
    db.refresh(alert)
    return alert


def close(db: Session, alert: Alert, username: str, note: str | None) -> Alert:
    if alert.status == "closed":
        raise ValueError("La alerta ya está cerrada.")
    alert.status = "closed"
    alert.closed_at = datetime.now(UTC)
    alert.closed_by = username
    alert.closed_note = (note or "")[:1000] or None
    db.commit()
    db.refresh(alert)
    return alert
