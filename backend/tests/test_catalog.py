from sqlalchemy import text

from app.services.catalog import REQUIRED_SOURCE_FIELDS


def test_ficha_completa_tiene_completitud_1(client, tokens):
    body = {
        "code": "CAT_FULL",
        "name": "Fuente completa",
        "institution": "Inst",
        "description": "Desc",
        "url": "https://example.org/datos",
        "access_type": "descarga",
        "license": "CC BY 4.0",
        "spatial_coverage": "Perú",
        "temporal_coverage": "2010–2025",
        "update_frequency": "Mensual",
        "formats": ["CSV", "CSV", " XLSX "],
        "themes": ["agua"],
        "contact": "datos@example.org",
    }
    r = client.post("/api/sources", headers=tokens["operador"], json=body)
    assert r.status_code == 201
    out = r.json()
    assert out["metadata_completeness"] == 1.0
    assert out["formats"] == ["CSV", "XLSX"]  # limpieza y deduplicación


def test_ficha_minima_completitud_parcial(client, tokens):
    r = client.post(
        "/api/sources", headers=tokens["operador"], json={"code": "CAT_MIN", "name": "Mínima", "institution": "Inst", "access_type": "api"}
    )
    assert r.json()["metadata_completeness"] == round(3 / len(REQUIRED_SOURCE_FIELDS), 4)


def test_validaciones_de_fuente(client, tokens):
    h = tokens["operador"]
    assert (
        client.post(
            "/api/sources", headers=h, json={"code": "cat bad", "name": "Xyz", "institution": "Inst", "access_type": "api"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/sources", headers=h, json={"code": "CAT_X", "name": "Xyz", "institution": "Inst", "access_type": "ftp"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/sources",
            headers=h,
            json={"code": "CAT_X", "name": "Xyz", "institution": "Inst", "access_type": "api", "url": "no-es-url"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/sources", headers=h, json={"code": "SINIA", "name": "Duplicada", "institution": "Inst", "access_type": "api"}
        ).status_code
        == 409
    )


def test_busqueda_y_filtros(client, tokens):
    h = tokens["consulta"]
    by_text = client.get("/api/sources", headers=h, params={"q": "biodiversity"}).json()
    assert [s["code"] for s in by_text["items"]] == ["GBIF"]
    by_theme = client.get("/api/sources", headers=h, params={"theme": "meteorologia"}).json()
    assert "SENAMHI" in [s["code"] for s in by_theme["items"]]
    by_access = client.get("/api/sources", headers=h, params={"access_type": "api"}).json()
    assert all(s["access_type"] == "api" for s in by_access["items"])


def test_fuentes_institucionales_pendientes_de_verificacion(client, tokens):
    items = {s["code"]: s for s in client.get("/api/sources", headers=tokens["consulta"], params={"limit": 200}).json()["items"]}
    for code in ("SINIA", "SENAMHI", "ANA", "GBIF"):
        assert items[code]["verification_status"] == "pendiente" and items[code]["is_synthetic"] is False
    assert items["ANA"]["station_count"] == 11 and items["ANA"]["dataset_count"] == 1


def test_estaciones_bbox_postgis(client, tokens):
    h = tokens["consulta"]
    inside = client.get("/api/stations", headers=h, params={"bbox": "-79.1,-8.2,-78.9,-8.0"}).json()
    codes = {s["code"] for s in inside}
    assert codes == {"SYN-CA-MOC-03", "SYN-CA-MOC-04", "SYN-MET-TRU"}
    assert client.get("/api/stations", headers=h, params={"bbox": "1,2,3"}).status_code == 422


def test_geometria_generada_coincide_con_lat_lon(db):
    rows = db.execute(text("SELECT latitude, longitude, ST_Y(geom), ST_X(geom), ST_SRID(geom) FROM station")).all()
    assert rows and all(abs(a - c) < 1e-9 and abs(b - d) < 1e-9 and srid == 4326 for a, b, c, d, srid in rows)


def test_consulta_de_observaciones(client, tokens):
    h = tokens["analista"]
    r = client.get("/api/observations", headers=h, params={"variable": "AS", "station": "SYN-CA-MOC-01", "limit": 5}).json()
    assert r["total"] > 50 and len(r["items"]) == 5
    item = r["items"][0]
    assert item["unit"] == "mg/L" and item["dataset_version"] == 1 and item["is_synthetic"] is True
    assert item["exceeds_eca"] == (item["value"] > 0.1)
    real = client.get("/api/observations", headers=h, params={"origin": "real"}).json()
    assert real["total"] == 0  # aún no hay datos reales cargados
    periodo = client.get(
        "/api/observations",
        headers=h,
        params={"variable": "PRECIP", "from": "2017-03-01T00:00:00-05:00", "to": "2017-04-01T00:00:00-05:00"},
    ).json()
    assert {i["observed_at"][:7] for i in periodo["items"]} == {"2017-03"}


def test_trazabilidad_de_observaciones(db):
    sin_version = db.execute(text("SELECT count(*) FROM observation WHERE dataset_version_id IS NULL")).scalar_one()
    assert sin_version == 0
    row = (
        db.execute(
            text("""
        SELECT o.id, s.code AS station, v.code AS variable, dv.version, d.code AS dataset, src.code AS source, dv.checksum_sha256
        FROM observation o JOIN station s ON s.id=o.station_id JOIN variable v ON v.id=o.variable_id
        JOIN dataset_version dv ON dv.id=o.dataset_version_id JOIN dataset d ON d.id=dv.dataset_id
        JOIN source src ON src.id=d.source_id LIMIT 1""")
        )
        .mappings()
        .one()
    )
    assert row["source"] in {"ANA", "SENAMHI"} and len(row["checksum_sha256"]) == 64


def test_restricciones_de_base_de_datos(db):
    import pytest
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        db.execute(text("UPDATE observation SET quality_flag='bueno' WHERE id=(SELECT min(id) FROM observation)"))
    db.rollback()
    with pytest.raises(IntegrityError):
        db.execute(text("UPDATE station SET latitude=120 WHERE id=(SELECT min(id) FROM station)"))
    db.rollback()
