"""Carga idempotente de datos semilla.

Uso:  python -m app.seed.run [--reset-synthetic] [--skip-observations]

- Roles y permisos: crea los que falten. Los permisos por defecto solo se asignan a roles nuevos, para no
  sobrescribir cambios hechos desde la administración; los permisos nuevos se añaden siempre al rol admin.
- Usuarios demo: uno por rol, con DEMO_PASSWORD. Solo se crean si no existen.
- Catálogo: fuentes y variables por código, sin sobrescribir ediciones.
- Observaciones SINTÉTICAS: un dataset por fuente simulada, versión 1, con checksum del generador.
  --reset-synthetic borra solo datos de origen 'synthetic' y los vuelve a generar.
"""

import argparse
import logging
import time
from datetime import UTC, datetime

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import AppSetting, Dataset, DatasetVersion, Observation, Permission, Role, Source, Station, User, Variable
from app.rbac import PERMISSIONS, ROLES
from app.seed import catalog_data as cd
from app.seed.synthetic import GENERATOR_VERSION, checksum, generate
from app.services import audit as audit_svc

log = logging.getLogger("seed")

SYN_DATASETS = (
    {
        "code": "SYN-ANA-CALIDAD-AGUA-LL",
        "source": "ANA",
        "title": "[SINTÉTICO] Vigilancia mensual de calidad de agua superficial — cuencas de La Libertad (esquema tipo ANA)",
        "theme": "calidad_agua",
        "stations": cd.STATIONS,
        "station_type": "calidad_agua",
    },
    {
        "code": "SYN-SENAMHI-MET-LL",
        "source": "SENAMHI",
        "title": "[SINTÉTICO] Meteorología mensual — La Libertad (esquema tipo SENAMHI)",
        "theme": "meteorologia",
        "stations": cd.MET_STATIONS,
        "station_type": "meteorologica",
    },
)


def seed_rbac(db: Session) -> dict:
    perms = {p.code: p for p in db.execute(select(Permission)).scalars()}
    new_perms = []
    for p in PERMISSIONS:
        if p.code not in perms:
            perms[p.code] = Permission(code=p.code, module=p.module, description=p.description)
            db.add(perms[p.code])
            new_perms.append(p.code)
    db.flush()
    created_roles = []
    for r in ROLES:
        role = db.execute(select(Role).where(Role.code == r.code)).scalar_one_or_none()
        if role is None:
            role = Role(code=r.code, name=r.name, description=r.description, dashboard=r.dashboard)
            role.permissions = [perms[c] for c in sorted(r.permissions)]
            db.add(role)
            created_roles.append(r.code)
        elif r.code == "admin":
            missing = [perms[c] for c in r.permissions if c not in role.permission_codes]
            role.permissions.extend(missing)
    db.flush()
    return {"permissions_created": new_perms, "roles_created": created_roles}


def seed_users(db: Session) -> list[str]:
    s = get_settings()
    created = []
    pwd_hash = None
    for u in cd.DEMO_USERS:
        if db.execute(select(User.id).where(User.username == u["username"])).first():
            continue
        pwd_hash = pwd_hash or hash_password(s.demo_password)
        role = db.execute(select(Role).where(Role.code == u["role"])).scalar_one()
        db.add(
            User(username=u["username"], email=f"{u['username']}@example.org", full_name=u["full_name"], role=role, password_hash=pwd_hash)
        )
        created.append(u["username"])
    db.flush()
    return created


def seed_catalog(db: Session) -> dict:
    out = {"sources": [], "variables": [], "settings": []}
    for src in cd.SOURCES:
        if not db.execute(select(Source.id).where(Source.code == src["code"])).first():
            db.add(Source(**src, verification_status="pendiente", verification_notes=cd.PENDING_NOTE, is_synthetic=False))
            out["sources"].append(src["code"])
    for var in cd.VARIABLES:
        if not db.execute(select(Variable.id).where(Variable.code == var["code"])).first():
            db.add(Variable(**var))
            out["variables"].append(var["code"])
    for st in cd.APP_SETTINGS:
        if db.get(AppSetting, st["key"]) is None:
            db.add(AppSetting(**st))
            out["settings"].append(st["key"])
    db.flush()
    return out


def reset_synthetic(db: Session) -> int:
    n = db.execute(delete(Observation).where(Observation.is_synthetic.is_(True))).rowcount
    syn_ds = select(Dataset.id).where(Dataset.origin == "synthetic")
    db.execute(delete(DatasetVersion).where(DatasetVersion.dataset_id.in_(syn_ds)))
    db.execute(delete(Dataset).where(Dataset.origin == "synthetic"))
    db.execute(delete(Station).where(Station.is_synthetic.is_(True)))
    db.flush()
    return n


def seed_synthetic(db: Session, random_state: int) -> dict:
    if db.execute(select(Dataset.id).where(Dataset.origin == "synthetic")).first():
        return {"skipped": "ya existen datasets sintéticos"}
    bundle = generate(random_state)
    df = bundle.observations
    sources = {s.code: s for s in db.execute(select(Source)).scalars()}
    variables = {v.code: v.id for v in db.execute(select(Variable)).scalars()}
    units = {v["code"]: v["canonical_unit"] for v in cd.VARIABLES}
    station_ids: dict[str, int] = {}
    summary = {}
    for spec in SYN_DATASETS:
        src = sources[spec["source"]]
        for st in spec["stations"]:
            station = Station(
                code=st["code"],
                name=st["name"],
                source_id=src.id,
                station_type=spec["station_type"],
                latitude=st["lat"],
                longitude=st["lon"],
                altitude_m=st["alt"],
                crs_original="EPSG:4326",
                basin=st["basin"],
                water_body=st.get("water_body"),
                region="La Libertad",
                province=st["province"],
                is_synthetic=True,
            )
            db.add(station)
            db.flush()
            station_ids[st["code"]] = station.id
        codes = {st["code"] for st in spec["stations"]}
        part = df[df["station_code"].isin(codes)]
        ds = Dataset(
            code=spec["code"],
            title=spec["title"],
            source_id=src.id,
            origin="synthetic",
            theme=spec["theme"],
            license="Datos sintéticos de demostración — sin restricciones",
            description="Generado por app.seed.synthetic. No representa mediciones reales; no usar como evidencia empírica.",
        )
        db.add(ds)
        db.flush()
        version = DatasetVersion(
            dataset_id=ds.id,
            version=1,
            checksum_sha256=checksum(part.reset_index(drop=True)),
            record_count=len(part),
            file_name=None,
            params={
                "generator": "app.seed.synthetic",
                "generator_version": GENERATOR_VERSION,
                "random_state": random_state,
                "bundle_checksum": bundle.checksum,
            },
            notes="Versión inicial generada por la semilla.",
        )
        db.add(version)
        db.flush()
        rows = [
            {
                "station_id": station_ids[r.station_code],
                "variable_id": variables[r.variable_code],
                "observed_at": r.observed_at.to_pydatetime(),
                "value": float(r.value),
                "raw_value": repr(float(r.value)),
                "raw_unit": units[r.variable_code],
                "dataset_version_id": version.id,
                "quality_flag": "unchecked",
                "is_synthetic": True,
            }
            for r in part.itertuples(index=False)
        ]
        for i in range(0, len(rows), 5000):
            db.execute(insert(Observation), rows[i : i + 5000])
        summary[spec["code"]] = len(rows)
    summary["checksum"] = bundle.checksum
    return summary


def run(reset: bool = False, skip_observations: bool = False) -> dict:
    s = get_settings()
    started = datetime.now(UTC)
    t0 = time.perf_counter()
    result: dict = {}
    with SessionLocal() as db:
        result["rbac"] = seed_rbac(db)
        result["users"] = seed_users(db)
        result["catalog"] = seed_catalog(db)
        if reset:
            result["reset_observations"] = reset_synthetic(db)
        if not skip_observations:
            result["synthetic"] = seed_synthetic(db, s.seed_random_state)
        db.commit()
    audit_svc.record(
        SessionLocal,
        started_at=started,
        finished_at=datetime.now(UTC),
        duration_ms=int((time.perf_counter() - t0) * 1000),
        username="system",
        role="proceso",
        module="M13",
        operation="seed.run",
        outcome="success",
        resource_type="seed",
        changes={k: v for k, v in result.items() if k != "synthetic"} | {"synthetic": result.get("synthetic")},
        note=f"random_state={s.seed_random_state}",
    )
    return result


def main() -> None:
    configure_logging(get_settings().log_level)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reset-synthetic", action="store_true")
    ap.add_argument("--skip-observations", action="store_true")
    args = ap.parse_args()
    result = run(reset=args.reset_synthetic, skip_observations=args.skip_observations)
    log.info("Semilla aplicada: %s", result)


if __name__ == "__main__":
    main()
