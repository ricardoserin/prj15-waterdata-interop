# M02 · Catálogo de fuentes y estaciones, con ficha de metadatos y edición autorizada.
from __future__ import annotations

import streamlit as st

from core import state, ui
from views import fail, page

ACCESS = {"api": "API", "descarga": "Descarga", "portal": "Portal", "servicio_ogc": "Servicio OGC", "carga_manual": "Carga manual"}
STATUS = {"activa": "Activa", "en_evaluacion": "En evaluación", "inactiva": "Inactiva"}
VERIFY = {"pendiente": "Pendiente", "verificada": "Verificada", "sin_acceso": "Sin acceso"}


@page("M02", "Catálogo de fuentes", "sources:read")
def render() -> None:
    api = state.client()
    ui.page_header(
        "M02 · Catálogo",
        "Fuentes, metadatos y estaciones",
        "Cada fuente declara acceso, licencia, cobertura y estado de verificación. La completitud de metadatos "
        "se calcula sobre los campos obligatorios y condiciona el uso de la fuente en análisis.",
    )

    tabs = st.tabs(["Fuentes", "Datasets"])
    with tabs[0]:
        _sources(api)
    with tabs[1]:
        _datasets(api)


def _sources(api) -> None:
    c1, c2, c3 = st.columns([2.2, 1.1, 1.1])
    q = c1.text_input("Buscar por código, nombre, institución o descripción", key="cat_q")
    access = c2.selectbox("Tipo de acceso", ["—"] + list(ACCESS), format_func=lambda v: "Todos" if v == "—" else ACCESS[v], key="cat_access")
    status = c3.selectbox("Estado", ["—"] + list(STATUS), format_func=lambda v: "Todos" if v == "—" else STATUS[v], key="cat_status")

    try:
        data = api.get(
            "/api/sources",
            {"q": q or None, "access_type": None if access == "—" else access, "status": None if status == "—" else status, "limit": 200},
        )
        stations = api.get("/api/stations")
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    sources = data["items"]
    if not sources:
        ui.empty("No hay fuentes que coincidan con la búsqueda.")
        return

    rows = [
        {
            "code": s["code"],
            "name": s["name"],
            "institution": s["institution"],
            "access": ACCESS.get(s["access_type"], s["access_type"]),
            "status": STATUS.get(s["status"], s["status"]),
            "verify": VERIFY.get(s["verification_status"], s["verification_status"]),
            "license": s["license"] or "sin declarar",
            "completeness": s["metadata_completeness"],
            "datasets": s["dataset_count"],
            "stations": s["station_count"],
        }
        for s in sources
    ]
    ui.table(
        rows,
        [
            {"key": "code", "label": "Código", "kind": "text"},
            {"key": "name", "label": "Fuente", "kind": "text"},
            {"key": "access", "label": "Acceso", "kind": "text"},
            {"key": "verify", "label": "Verificación", "kind": "text"},
            {"key": "completeness", "label": "Completitud", "unit": "%", "kind": "percent", "decimals": 1},
        ],
        export_columns=[
            {"key": "code", "label": "Código", "kind": "text"},
            {"key": "name", "label": "Fuente", "kind": "text"},
            {"key": "institution", "label": "Institución", "kind": "text"},
            {"key": "access", "label": "Acceso", "kind": "text"},
            {"key": "status", "label": "Estado", "kind": "text"},
            {"key": "verify", "label": "Verificación", "kind": "text"},
            {"key": "license", "label": "Licencia", "kind": "text"},
            {"key": "completeness", "label": "Completitud", "unit": "%", "kind": "percent", "decimals": 1},
            {"key": "datasets", "label": "Datasets", "kind": "integer"},
            {"key": "stations", "label": "Estaciones", "kind": "integer"},
        ],
        number=1,
        title=f"Fuentes catalogadas ({len(sources)})",
        source="Fuente: catálogo M02 · la completitud pondera campos obligatorios de la ficha de metadatos.",
        interpretation_data={
            "resumen": f"Se listan {len(sources)} fuentes. La verificación de acceso y la licencia son los campos que más limitan su uso conjunto.",
            "hallazgos": [
                f"{sum(1 for s in sources if s['verification_status'] != 'verificada')} fuentes no tienen acceso verificado.",
                f"{sum(1 for s in sources if not s['license'])} fuentes no declaran licencia.",
            ],
            "significado": "Una fuente sin licencia clara no debería alimentar un análisis publicado: el catálogo lo advierte antes de la carga.",
            "limitaciones": ["El estado de verificación es una foto con fecha; el portal de origen puede cambiarlo."],
        },
        key="catalog-table",
    )

    st.divider()
    ui.section("Ficha de la fuente", "Seleccione una fuente para revisar metadatos, restricciones y estaciones asociadas.")
    chosen = st.selectbox("Fuente", [s["code"] for s in sources], format_func=lambda c: next(f"{c} · {s['name']}" for s in sources if s["code"] == c), key="cat_pick")
    src = next(s for s in sources if s["code"] == chosen)
    _detail(src, can_write=state.can("sources:write"))
    _stations([s for s in stations if s["source_code"] == chosen], chosen)


def _datasets(api) -> None:
    try:
        data = api.get("/api/datasets", {"limit": 200})
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return
    datasets = data["items"]
    if not datasets:
        ui.empty("No hay datasets registrados.")
        return

    rows = [
        {
            "code": d["code"],
            "title": d["title"],
            "source": d["source_code"],
            "theme": d["theme"] or "—",
            "license": d["license"] or "sin declarar",
            "records": d["record_count"],
            "versions": len(d["versions"]),
            "completeness": d["metadata_completeness"],
        }
        for d in datasets
    ]
    ui.table(
        rows,
        [
            {"key": "code", "label": "Código", "kind": "text"},
            {"key": "title", "label": "Título", "kind": "text"},
            {"key": "source", "label": "Fuente", "kind": "text"},
            {"key": "theme", "label": "Tema", "kind": "text"},
            {"key": "license", "label": "Licencia", "kind": "text"},
            {"key": "records", "label": "Registros", "kind": "integer"},
            {"key": "versions", "label": "Versiones", "kind": "integer"},
            {"key": "completeness", "label": "Completitud", "unit": "%", "kind": "percent", "decimals": 1},
        ],
        number=1,
        title=f"Datasets registrados ({len(datasets)})",
        source="Fuente: catálogo M02 · la completitud pondera título, descripción, licencia y tema.",
        interpretation_data={
            "resumen": f"Se listan {len(datasets)} datasets con sus versiones y registros.",
            "hallazgos": [
                f"{sum(1 for d in datasets if not d['license'])} datasets no declaran licencia.",
                f"{sum(1 for d in datasets if not d['theme'])} datasets no tienen tema asignado.",
            ],
            "significado": "La completitud de metadatos de dataset condiciona su reutilización interoperable.",
            "limitaciones": ["El conteo de registros es la suma de las versiones; puede haber solapamiento entre versiones."],
        },
        key="datasets-table",
    )

    st.divider()
    ui.section("Ficha del dataset", "Seleccione un dataset para revisar sus versiones y editar sus metadatos.")
    chosen_code = st.selectbox("Dataset", [d["code"] for d in datasets], key="ds_pick")
    d = next(d for d in datasets if d["code"] == chosen_code)
    c1, c2 = st.columns([1.6, 1], gap="large")
    with c1:
        st.markdown(f"**{d['title']}** · `{d['code']}`")
        st.write(d["description"] or "Sin descripción registrada.")
        st.markdown(
            f"<div style='font-size:.82rem;'><b>Fuente.</b> {d['source_code']} · <b>Origen.</b> {d['origin']} · "
            f"<b>Licencia.</b> {d['license'] or 'sin declarar'} · <b>Tema.</b> {d['theme'] or '—'}</div>",
            unsafe_allow_html=True,
        )
        if d["versions"]:
            vrows = [{"version": v["version"], "records": v["record_count"], "file": v["file_name"] or "—", "created": (v["created_at"] or "")[:19]} for v in d["versions"]]
            ui.table(
                vrows,
                [
                    {"key": "version", "label": "Versión", "kind": "integer"},
                    {"key": "records", "label": "Registros", "kind": "integer"},
                    {"key": "file", "label": "Archivo", "kind": "text"},
                    {"key": "created", "label": "Creada", "kind": "text"},
                ],
                title="Versiones",
                source="Fuente: M03 · cada carga idempotente genera una versión.",
                key=f"ds-versions-{d['id']}",
            )
    with c2:
        st.metric("Completitud de metadatos", f"{d['metadata_completeness'] * 100:.0f} %")
        st.progress(min(max(d["metadata_completeness"], 0.0), 1.0))
        if state.can("sources:write"):
            with st.expander("Editar metadatos del dataset"):
                with st.form(f"ds-edit-{d['id']}"):
                    title = st.text_input("Título", value=d["title"])
                    description = st.text_area("Descripción", value=d["description"] or "", height=80)
                    license_ = st.text_input("Licencia", value=d["license"] or "")
                    theme = st.text_input("Tema", value=d["theme"] or "")
                    if st.form_submit_button("Guardar cambios", type="primary"):
                        try:
                            api.patch(
                                f"/api/datasets/{d['id']}",
                                {"title": title or None, "description": description or None, "license": license_ or None, "theme": theme or None},
                            )
                        except Exception as exc:  # noqa: BLE001
                            fail(exc)
                        else:
                            ui.flash("Metadatos del dataset actualizados. El cambio quedó en la bitácora.")
        else:
            st.caption("Su rol no permite editar metadatos (sources:write).")


def _detail(src: dict, *, can_write: bool) -> None:
    c1, c2 = st.columns([1.5, 1], gap="large")
    with c1:
        st.markdown(f"**{src['name']}** · {src['institution']}")
        st.write(src["description"] or "Sin descripción registrada.")
        meta = {
            "Acceso": ACCESS.get(src["access_type"], src["access_type"]),
            "URL": src["url"] or "—",
            "Licencia": src["license"] or "sin declarar",
            "Cobertura espacial": src["spatial_coverage"] or "—",
            "Cobertura temporal": src["temporal_coverage"] or "—",
            "Periodicidad": src["update_frequency"] or "—",
            "Formatos": ", ".join(src["formats"]) or "—",
            "Temáticas": ", ".join(src["themes"]) or "—",
            "Restricciones": src["restrictions"] or "—",
            "Contacto": src["contact"] or "—",
            "Verificación": f"{VERIFY.get(src['verification_status'])} · {src['verified_at'] or 'sin fecha'}",
            "Notas de verificación": src["verification_notes"] or "—",
        }
        for key, value in meta.items():
            st.markdown(f"<div style='font-size:.82rem;margin:.15rem 0;'><b>{key}.</b> {value}</div>", unsafe_allow_html=True)

    with c2:
        st.metric("Completitud de metadatos", f"{src['metadata_completeness'] * 100:.0f} %")
        st.progress(min(max(src["metadata_completeness"], 0.0), 1.0))
        st.caption(f"Meta del proyecto: ≥ 90 %. Datasets: {src['dataset_count']} · Estaciones: {src['station_count']}")
        if src["is_synthetic"]:
            st.markdown('<span class="prj-badge syn">Fuente sintética</span>', unsafe_allow_html=True)

        if can_write:
            with st.expander("Editar ficha (M02)"):
                fields = {
                    "url": src["url"] or "",
                    "license": src["license"] or "",
                    "restrictions": src["restrictions"] or "",
                    "verification_status": src["verification_status"],
                    "verification_notes": src["verification_notes"] or "",
                    "status": src["status"],
                }
                with st.form(f"edit-{src['id']}"):
                    url = st.text_input("URL", value=fields["url"])
                    license_ = st.text_input("Licencia", value=fields["license"])
                    restrictions = st.text_area("Restricciones", value=fields["restrictions"], height=70)
                    v_status = st.selectbox("Estado de verificación", list(VERIFY), index=list(VERIFY).index(fields["verification_status"]), format_func=lambda v: VERIFY[v])
                    v_notes = st.text_area("Notas de verificación", value=fields["verification_notes"], height=70)
                    status = st.selectbox("Estado de la fuente", list(STATUS), index=list(STATUS).index(fields["status"]), format_func=lambda v: STATUS[v])
                    if st.form_submit_button("Guardar cambios", type="primary"):
                        try:
                            state.client().patch(
                                f"/api/sources/{src['id']}",
                                {
                                    "url": url or None,
                                    "license": license_ or None,
                                    "restrictions": restrictions or None,
                                    "verification_status": v_status,
                                    "verification_notes": v_notes or None,
                                    "status": status,
                                    "verified_at": None,
                                },
                            )
                        except Exception as exc:  # noqa: BLE001
                            fail(exc)
                        else:
                            ui.flash("Ficha actualizada. El cambio quedó en la bitácora.")


def _stations(stations: list[dict], source_code: str) -> None:
    ui.section("Estaciones", f"{len(stations)} estaciones asociadas a {source_code}.")
    if not stations:
        ui.empty("Esta fuente no tiene estaciones registradas.")
        return
    rows = [
        {
            "code": s["code"],
            "name": s["name"],
            "type": s["station_type"],
            "lat": s["latitude"],
            "lon": s["longitude"],
            "alt": s["altitude_m"],
            "basin": s["basin"] or "—",
            "water": s["water_body"] or "—",
            "region": s["region"] or "—",
            "synthetic": "sí" if s["is_synthetic"] else "no",
        }
        for s in stations
    ]
    ui.table(
        rows,
        [
            {"key": "code", "label": "Código", "kind": "text"},
            {"key": "name", "label": "Estación", "kind": "text"},
            {"key": "type", "label": "Tipo", "kind": "text"},
            {"key": "lat", "label": "Latitud", "unit": "°", "kind": "number", "decimals": 4},
            {"key": "lon", "label": "Longitud", "unit": "°", "kind": "number", "decimals": 4},
            {"key": "alt", "label": "Altitud", "unit": "m", "kind": "number", "decimals": 0},
            {"key": "basin", "label": "Cuenca", "kind": "text"},
            {"key": "water", "label": "Cuerpo de agua", "kind": "text"},
            {"key": "region", "label": "Región", "kind": "text"},
            {"key": "synthetic", "label": "Sintética", "kind": "text"},
        ],
        number=2,
        title=f"Estaciones de {source_code}",
        source="Fuente: catálogo M02 · geometrías WGS84 (EPSG:4326).",
        interpretation_data={
            "resumen": f"La fuente aporta {len(stations)} estaciones; la distribución por cuenca condiciona cualquier comparación espacial.",
            "hallazgos": [
                f"{len({s['basin'] for s in stations if s['basin']})} cuencas representadas.",
                f"{sum(1 for s in stations if s['is_synthetic'])} estaciones son sintéticas y se identifican con el prefijo SYN-.",
            ],
            "significado": "La cobertura espacial no es aleatoria: las estaciones siguen la red de monitoreo institucional, no un diseño estadístico.",
            "limitaciones": ["La altitud y la cuenca provienen del catálogo y no se recalcularon a partir de un modelo de elevación."],
        },
        key=f"stations-{source_code}",
    )
