# M08 · Laboratorio de IA: ocho modelos, validación temporal, métricas, pruebas estadísticas y SHAP.
from __future__ import annotations

from datetime import date, datetime

import streamlit as st

from core import state, ui
from views import fail, page


def _inference(api) -> None:
    try:
        registry = api.get("/api/ml/experiments", {"limit": 100})
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return
    completed = [e for e in registry["items"] if e["status"] == "completed"]
    if not completed:
        ui.empty("Ejecute un experimento para poder hacer inferencia.")
        return

    options = {f"{e['created_at'][:19]} · {e['name']}": e["id"] for e in completed}
    choice = st.selectbox("Experimento", list(options), key="inf_exp")
    experiment_id = options[choice]
    try:
        detail = api.get(f"/api/ml/experiments/{experiment_id}")
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    artifact = (detail.get("result") or {}).get("artifact") or {}
    if not artifact.get("path"):
        ui.note("Este experimento no guardó el artefacto del modelo; ejecútelo de nuevo.")
        return

    features = artifact.get("features") or []
    medians = artifact.get("medians") or {}
    ui.section("Variables de entrada", "Deje el campo en blanco para usar la mediana del conjunto de entrenamiento.")
    values: dict = {}
    columns = st.columns(3)
    for index, name in enumerate(features):
        default = medians.get(name)
        values[name] = columns[index % 3].number_input(
            name,
            value=float(default) if default is not None else 0.0,
            format="%.3f",
            key=f"inf_{name}",
        )

    if st.button("Predecir", type="primary", use_container_width=True):
        try:
            with st.spinner("Prediciendo…"):
                result = api.post("/api/ml/predict", {"experiment_id": experiment_id, "features": values}, timeout=90)
        except Exception as exc:  # noqa: BLE001
            fail(exc)
        else:
            st.session_state["inf_result"] = result

    result = st.session_state.get("inf_result")
    if not result:
        return

    probability = float(result["probability"])
    exceeded = probability >= 0.5
    ui.kpis(
        [
            {"label": "Probabilidad de excedencia", "value": f"{probability:.1%}", "hint": f"umbral {result['threshold']}", "tone": "norm" if exceeded else "ok"},
            {"label": "Predicción", "value": result["predicted_class"], "hint": "próximo monitoreo", "tone": "norm" if exceeded else "ok"},
            {"label": "Severidad", "value": result["severity"], "hint": "banda definida", "tone": "norm" if exceeded else "ok"},
        ]
    )
    st.progress(min(max(probability, 0.0), 1.0))

    calibration = result.get("calibration")
    cal_global = result.get("calibration_global") or {}
    if calibration:
        st.markdown(
            f'<div class="prj-interp" style="border-left-color:#2f7d62;"><div class="hd">Calibración e incertidumbre (bootstrap precalculado)</div>'
            f'<p>Probabilidad cruda {probability:.1%}. En el bin más cercano (centro {calibration["bin_center"]:.2f}), '
            f'la fracción observada de excedencia es <b>{calibration["observed"]:.1%}</b> con IC 95 % '
            f'[{calibration["ci_low"]:.1%}, {calibration["ci_high"]:.1%}] (n = {calibration["bin_n"]}).</p>'
            f'<p style="opacity:.85">Calibración global: Brier {cal_global.get("brier")} · ECE {cal_global.get("ece")}.</p></div>',
            unsafe_allow_html=True,
        )
    out_of_range = result.get("out_of_range") or []
    if out_of_range:
        names = ", ".join(f"{o['feature']}={o['value']} (rango {o['min']}–{o['max']})" for o in out_of_range)
        st.warning(f"Variables fuera del rango de entrenamiento: {names}. La predicción es extrapolación.")

    contributions = result.get("contributions") or []
    if contributions:
        ui.table(
            contributions,
            [
                {"key": "feature", "label": "Variable", "kind": "text"},
                {"key": "value", "label": "Valor", "kind": "number", "decimals": 3},
                {"key": "contribution", "label": "Contribución", "kind": "number", "decimals": 4},
            ],
            number=1,
            title="Contribuciones locales a la predicción",
            source=f"M08 · modelo {result['model']} · las contribuciones corresponden a la explicación local.",
            interpretation_data={
                "resumen": f"La probabilidad de excedencia es {probability:.1%}; severidad {result['severity']}.",
                "hallazgos": ["El signo indica dirección: positivo aumenta la probabilidad; negativo la reduce."],
                "significado": "La explicación permite auditar por qué se predijo ese valor para esta muestra.",
                "limitaciones": ["La explicación describe el modelo, no el fenómeno ambiental."],
            },
            key="inf-contrib",
        )


def _live_optuna(api) -> None:
    with st.form("optuna_live"):
        c1, c2, c3 = st.columns(3)
        model = c1.selectbox("Modelo", ["XGBoost", "Random Forest", "LightGBM", "SVM"], key="opt_model")
        pruner = c2.selectbox("Poda", ["median", "hyperband", "none"], key="opt_pruner")
        trials = c3.slider("Trials", 5, 60, 20, key="opt_trials")
        c4, c5 = st.columns(2)
        seed = c4.number_input("Semilla", value=20251107, step=1, key="opt_seed")
        launch = c5.form_submit_button("Iniciar búsqueda", type="primary")

    if launch:
        try:
            job = api.post("/api/ml/optuna", {"model": model, "pruner": pruner, "trials": int(trials), "seed": int(seed)})
        except Exception as exc:  # noqa: BLE001
            fail(exc)
        else:
            st.session_state["optuna_job_id"] = job["id"]
            st.rerun()

    job_id = st.session_state.get("optuna_job_id")
    if not job_id:
        st.caption("Lance una búsqueda independiente o consulte la optimización del último experimento más abajo.")
        return

    try:
        job = api.get(f"/api/ml/optuna/{job_id}")
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return

    if job["status"] == "running":
        total = job.get("progress_total") or 0
        current = job.get("progress_current") or 0
        st.progress(current / total if total else 0.0)
        st.caption(f"Progreso: {current}/{total} trials completados.")
        if st.button("Actualizar estado", key="opt_refresh"):
            st.rerun()
        return

    if job["status"] != "completed":
        st.error(f"Búsqueda fallida: {job.get('error')}")
        return

    result = job.get("result") or {}
    trials = result.get("trials") or []
    st.success(f"Búsqueda completada: mejor valor {result.get('best_value')} · {result.get('best')}.")
    wrapped = {"tuning": {"trials": [{"fold": 1, **t} for t in trials], "best": result.get("best")}}
    ui.figure(
        "optuna_history",
        wrapped,
        number=1,
        title="Historial de optimización (búsqueda en vivo)",
        source="Fuente: M08/F7 · Optuna TPE, 5 folds estratificados, average precision.",
        data={
            "resumen": f"{len(trials)} trials; mejor {result.get('best_value')}.",
            "hallazgos": [f"Mejores hiperparámetros: {result.get('best')}."],
            "significado": "La búsqueda optimiza sobre validación cruzada; el conjunto de prueba no se toca.",
            "limitaciones": ["La métrica es la de validación cruzada, no la del conjunto de prueba."],
        },
        key="live-history",
    )
    ui.figure(
        "optuna_importance",
        wrapped,
        number=2,
        title="Importancia de hiperparámetros (búsqueda en vivo)",
        source="Fuente: M08/F7 · proxy por correlación de Pearson entre hiperparámetro y métrica.",
        data={
            "resumen": "Estima qué hiperparámetros mueven más la métrica en esta búsqueda.",
            "hallazgos": ["El signo indica si aumentar el hiperparámetro mejora o empeora."],
            "significado": "Orienta el rango en una segunda pasada.",
            "limitaciones": ["Es una aproximación; la importancia exacta la calcula Optuna."],
        },
        key="live-importance",
    )
    rows = [
        {
            "trial": t["trial"],
            "value": t["value"],
            "n_estimators": t.get("n_estimators"),
            "max_depth": t.get("max_depth"),
            "learning_rate": t.get("learning_rate"),
            "subsample": t.get("subsample"),
            "colsample_bytree": t.get("colsample_bytree"),
            "min_child_weight": t.get("min_child_weight"),
        }
        for t in trials
    ]
    ui.table(
        rows,
        [
            {"key": "trial", "label": "Trial", "kind": "integer"},
            {"key": "value", "label": "AP (CV)", "kind": "number", "decimals": 4},
            {"key": "n_estimators", "label": "n_estimators", "kind": "integer"},
            {"key": "max_depth", "label": "max_depth", "kind": "integer"},
            {"key": "learning_rate", "label": "learning_rate", "kind": "number", "decimals": 4},
            {"key": "subsample", "label": "subsample", "kind": "number", "decimals": 3},
            {"key": "colsample_bytree", "label": "colsample", "kind": "number", "decimals": 3},
            {"key": "min_child_weight", "label": "min_child_weight", "kind": "integer"},
        ],
        number=1,
        title=f"Trials de la búsqueda ({len(trials)})",
        source="M08/F7 · registro completo de la búsqueda; descargable.",
        interpretation_data={
            "resumen": f"{len(trials)} trials con sus hiperparámetros y su métrica de CV.",
            "hallazgos": [f"Mejores hiperparámetros: {result.get('best')}."],
            "significado": "El registro permite reproducir la búsqueda exacta.",
            "limitaciones": ["Los valores corresponden a CV, no al conjunto de prueba."],
        },
        key="live-trials",
    )


def _optuna(api, result: dict | None) -> None:
    _live_optuna(api)
    st.divider()
    if not result:
        ui.empty("Ejecute o cargue un experimento para ver la optimización de sus modelos.")
        return
    tuning = result.get("tuning") or {}
    trials = tuning.get("trials") or []
    if not trials:
        ui.empty("Este experimento no registró trials de Optuna.")
        return

    best = max(trials, key=lambda t: t["value"])
    nested = (result.get("models") or {}).get("XGBoost", {}).get("cv_nested") or {}
    ui.kpis(
        [
            {"label": "Trials completados", "value": ui.fmt_int(len(trials)), "hint": f"{len({t['fold'] for t in trials})} folds externos"},
            {"label": "Mejor valor (inner folds)", "value": f"{best['value']:.4f}", "hint": "average precision"},
            {"label": "AP media en outer folds", "value": f"{nested.get('mean', {}).get('average_precision', 0):.4f}" if nested.get("mean") else "—", "hint": "CV anidada 5×3"},
            {"label": "Desviación entre folds", "value": f"{nested.get('std', {}).get('average_precision', 0):.4f}" if nested.get("std") else "—", "hint": "estabilidad"},
        ]
    )

    ui.figure(
        "optuna_history",
        result,
        number=1,
        title="Historial de optimización por fold",
        source="Fuente: M08 · Optuna, TPE · 8 trials por fold externo, evaluados en 3 inner folds.",
        data={
            "resumen": f"{len(trials)} trials; el mejor alcanza {best['value']:.4f} de average precision.",
            "hallazgos": ["Cada curva corresponde a un fold externo; la dispersión indica sensibilidad a la partición."],
            "significado": "La optimización busca hiperparámetros sin tocar el conjunto de prueba; la evaluación final es única por fold.",
            "limitaciones": ["La métrica mostrada es la de los inner folds, no la del conjunto de prueba."],
        },
        key="optuna-history",
    )
    ui.figure(
        "optuna_importance",
        result,
        number=2,
        title="Importancia de hiperparámetros",
        source="Fuente: M08 · proxy por correlación de Spearman entre hiperparámetro y métrica.",
        data={
            "resumen": "Estima qué hiperparámetros mueven más la métrica a partir de los trials.",
            "hallazgos": ["El signo indica si aumentar el hiperparámetro mejora (positivo) o empeora (negativo)."],
            "significado": "Orienta el rango de búsqueda en una segunda pasada.",
            "limitaciones": ["Es una aproximación; la importancia exacta la calcula Optuna en el backend."],
        },
        key="optuna-importance",
    )

    rows = [
        {
            "fold": t["fold"],
            "trial": t["trial"],
            "value": t["value"],
            "n_estimators": t.get("n_estimators"),
            "max_depth": t.get("max_depth"),
            "learning_rate": t.get("learning_rate"),
            "subsample": t.get("subsample"),
            "colsample_bytree": t.get("colsample_bytree"),
            "min_child_weight": t.get("min_child_weight"),
        }
        for t in trials
    ]
    ui.table(
        rows,
        [
            {"key": "fold", "label": "Fold", "kind": "integer"},
            {"key": "trial", "label": "Trial", "kind": "integer"},
            {"key": "value", "label": "AP (inner)", "kind": "number", "decimals": 4},
            {"key": "n_estimators", "label": "n_estimators", "kind": "integer"},
            {"key": "max_depth", "label": "max_depth", "kind": "integer"},
            {"key": "learning_rate", "label": "learning_rate", "kind": "number", "decimals": 4},
            {"key": "subsample", "label": "subsample", "kind": "number", "decimals": 3},
            {"key": "colsample_bytree", "label": "colsample", "kind": "number", "decimals": 3},
            {"key": "min_child_weight", "label": "min_child_weight", "kind": "integer"},
        ],
        number=1,
        title=f"Trials de Optuna ({len(trials)})",
        source="M08 · registro completo de la búsqueda; descargable para auditoría.",
        interpretation_data={
            "resumen": f"{len(trials)} trials con sus hiperparámetros y su métrica en los inner folds.",
            "hallazgos": [f"Mejores hiperparámetros: {tuning.get('best')}."],
            "significado": "El registro permite reproducir exactamente qué se probó y por qué se eligió la configuración final.",
            "limitaciones": ["Los valores corresponden a los inner folds; el desempeño final se mide sobre la prueba."],
        },
        key="optuna-trials",
    )


def _short_name(name: str) -> str:
    return {
        "Regresión logística": "Reg. logística",
        "Random Forest": "Random Forest",
        "XGBoost": "XGBoost",
        "Híbrido A · soft voting": "Híbrido A",
        "Híbrido B · stacking": "Híbrido B",
    }.get(name, name)


def _dataset_card(api, origin: str) -> dict | None:
    key = f"ml_ds_{origin}"
    if key in st.session_state:
        return st.session_state[key]
    try:
        data = api.get("/api/ml/dataset", {"origin": origin})
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return None
    st.session_state[key] = data
    return data


def _model_fichas(api) -> list[dict]:
    key = "ml_fichas"
    if key not in st.session_state:
        try:
            st.session_state[key] = api.get("/api/ml/models")
        except Exception:  # noqa: BLE001
            st.session_state[key] = []
    return st.session_state[key]


def _model_overrides_editor(fichas: list[dict]) -> dict | None:
    """Editor opcional de parámetros iniciales por modelo; devuelve solo los cambiados."""
    overrides: dict[str, dict] = {}
    with st.expander("Parámetros iniciales por modelo (opcional)", expanded=False):
        st.caption("Modifique los valores por defecto. Solo se envían los parámetros que cambien.")
        for ficha in fichas:
            name = ficha.get("name")
            defaults = ficha.get("defaults") or {}
            if not defaults:
                continue
            with st.container(border=True):
                st.markdown(f"**{name}**")
                for key, val in defaults.items():
                    wkey = f"mo_{name}_{key}"
                    if isinstance(val, bool):
                        cur = st.checkbox(key, value=bool(val), key=wkey)
                    elif isinstance(val, int):
                        cur = st.number_input(key, value=int(val), step=1, key=wkey)
                    elif isinstance(val, float):
                        cur = st.number_input(key, value=float(val), step=0.01, format="%.4f", key=wkey)
                    elif isinstance(val, (list, tuple)):
                        cur = st.text_input(key, value=",".join(str(v) for v in val), key=wkey)
                        cur = [int(x.strip()) for x in cur.split(",") if x.strip()] or list(val)
                    else:
                        cur = st.text_input(key, value=str(val), key=wkey)
                    if cur != val:
                        overrides.setdefault(name, {})[key] = cur
    return overrides or None


@page("M08", "Laboratorio de IA", "ml:read")
def render() -> None:
    api = state.client()
    ui.page_header(
        "M08 · Laboratorio de IA",
        "Excedencia futura de DBO₅",
        "Ocho modelos comparados sobre la misma partición cronológica 70/15/15: regresión logística, Random Forest, XGBoost, LightGBM, SVM, MLP, "
        "soft voting y stacking. Métricas con intervalos, pruebas pareadas y explicabilidad SHAP.",
    )

    origin = st.selectbox("Origen de los datos", ["all", "synthetic", "real"], format_func=lambda v: {"all": "Todos", "synthetic": "Sintéticos", "real": "Reales"}[v], key="ml_origin")
    preview = _dataset_card(api, origin)
    if preview:
        ui.kpis(
            [
                {"label": "Filas modelables", "value": ui.fmt_int(preview["n_rows"]), "hint": f"{preview['stations']} estaciones"},
                {"label": "Positivos", "value": ui.fmt_int(preview["n_positives"]), "hint": f"tasa {preview['positive_rate'] * 100:.1f} %", "tone": "ochre"},
                {"label": "Atributos", "value": ui.fmt_int(len(preview["features"])), "hint": "rezagos, contemporáneas, estacionalidad"},
                {"label": "Periodo", "value": preview["period"][0][:4] + "–" + preview["period"][1][:4], "hint": "mensual"},
                {"label": "Huella del dataset", "value": preview["hash"][:10], "hint": "SHA-256 de la matriz de modelado"},
            ]
        )
        split = preview.get("split")
        if split:
            ui.table(
                [
                    {"conjunto": "Entrenamiento (70 %)", "filas": split["train"]["rows"], "positivos": split["train"]["positives"], "estaciones": split["train"]["stations"]},
                    {"conjunto": "Validación (15 %)", "filas": split["val"]["rows"], "positivos": split["val"]["positives"], "estaciones": split["val"]["stations"]},
                    {"conjunto": "Prueba (15 %)", "filas": split["test"]["rows"], "positivos": split["test"]["positives"], "estaciones": split["test"]["stations"]},
                ],
                [
                    {"key": "conjunto", "label": "Conjunto", "kind": "text"},
                    {"key": "filas", "label": "Filas", "kind": "integer"},
                    {"key": "positivos", "label": "Positivos", "kind": "integer"},
                    {"key": "estaciones", "label": "Estaciones", "kind": "integer"},
                ],
                title="Partición cronológica 70/15/15",
                source=f"Fuente: M08 · {split['method']} · {split.get('note', '')}",
                interpretation_data={
                    "resumen": f"{split['train']['rows']} filas de entrenamiento, {split['val']['rows']} de validación y {split['test']['rows']} de prueba.",
                    "hallazgos": ["La partición es cronológica (por meses), no aleatoria, para evitar fugas de información futura."],
                    "significado": "Los modelos se entrenan en el 70 %; la validación (15 %) selecciona el modelo; la prueba (15 %) se evalúa una sola vez.",
                    "limitaciones": ["Con pocos meses o estaciones, los bloques pueden quedar desbalanceados; se reportan los conteos reales."],
                },
                key="ml-split",
            )
        st.caption("Objetivo: DBO₅ del siguiente monitoreo (≤ 2 meses) superior a 15 mg/L. Los atributos no usan información posterior a t.")

    if state.can("ml:train"):
        job_id = st.session_state.get("ml_job_id")
        if job_id:
            try:
                job = api.get(f"/api/ml/experiments/{job_id}")
            except Exception as exc:  # noqa: BLE001
                fail(exc)
            else:
                if job["status"] == "running":
                    total = job.get("progress_total") or 1
                    current = job.get("progress_current") or 0
                    st.progress(min(max(current / total, 0.0), 1.0))
                    st.caption(f"Entrenando los ocho modelos… {current}/{total} pasos.")
                    if st.button("Actualizar estado", key="ml_refresh", use_container_width=True):
                        st.rerun()
                else:
                    st.session_state.pop("ml_job_id", None)
                    st.session_state["ml_last"] = job
                    if job["status"] == "completed":
                        ui.flash(f"Experimento completado en {job['result']['elapsed_seconds']} s.")
                    else:
                        ui.flash(f"Experimento fallido: {job.get('error')}", kind="error")
        else:
            source_codes = ["Todas"]
            try:
                srcs = api.get("/api/sources", {"limit": 200})["items"]
                source_codes += [s["code"] for s in srcs]
            except Exception:  # noqa: BLE001
                pass
            fichas = _model_fichas(api)
            overrides = _model_overrides_editor(fichas)
            with st.form("ml-run"):
                c1, c2 = st.columns([2.2, 1.2])
                name = c1.text_input("Nombre del experimento", value=f"DBO5 · {date.today().isoformat()}")
                seed = c2.number_input("Semilla", min_value=1, max_value=999_999_999, value=20251107, step=1)
                c4, c5, c6 = st.columns([1.4, 1.3, 1.0])
                source = c4.selectbox("Fuente", source_codes, format_func=lambda v: "Todas" if v == "Todas" else v, key="ml_source")
                threshold = c5.number_input("Umbral (mg/l)", min_value=0.1, max_value=100_000.0, value=15.0, step=0.5, help="ECA Perú = 15 · BOD superficial GEMStat = 5")
                submitted = c6.form_submit_button("Entrenar", type="primary", use_container_width=True)
            if submitted:
                try:
                    job = api.post(
                        "/api/ml/experiments",
                        {
                            "name": name,
                            "origin": origin,
                            "seed": int(seed),
                            "source": None if source == "Todas" else source,
                            "threshold": float(threshold),
                            "model_overrides": overrides,
                        },
                    )
                except Exception as exc:  # noqa: BLE001
                    fail(exc)
                else:
                    st.session_state["ml_job_id"] = job["id"]
                    st.rerun()
    else:
        ui.note("Su rol puede consultar experimentos, pero no entrenar modelos (ml:train).")

    result = (st.session_state.get("ml_last") or {}).get("result")
    tabs = st.tabs(["Metodología", "Resultados", "Experimentos registrados", "Inferencia", "Optuna"])
    with tabs[0]:
        _metodologia()
    with tabs[1]:
        if result:
            _render_result(st.session_state["ml_last"], result)
        else:
            ui.empty("Ejecute un experimento o cargue uno del registro para ver los resultados.")
    with tabs[2]:
        _registry(api)
    with tabs[3]:
        _inference(api)
    with tabs[4]:
        _optuna(api, result)


def _metodologia() -> None:
    """Flujo metodológico de ML en 4 fases, con los parámetros reales de la plataforma."""
    ui.section(
        "Flujo metodológico de aprendizaje automático",
        "Cuatro fases secuenciales, de la preparación de datos a los resultados y conclusiones.",
    )
    phases = [
        (
            "Fase 1 · Preparación de datos",
            [
                "**Recopilación y limpieza**: ingesta de archivos (CSV/XLSX/JSON/GeoJSON) con reglas de calidad.",
                "**Codificación y normalización**: `StandardScaler` + imputación de medianas en el pipeline.",
                "**Dataset preprocesado**: pivot por estación/mes, rezagos, media móvil y estacionalidad.",
                "**División de datos**: partición cronológica 70/15/15 (entrenamiento 70 % · validación 15 % · prueba 15 %).",
            ],
        ),
        (
            "Fase 2 · Selección y configuración",
            [
                "**Algoritmos base**: Regresión logística, Random Forest, XGBoost, LightGBM, SVM y MLP.",
                "**Modelos híbridos**: soft voting y stacking.",
                "**Parámetros iniciales**: hiperparámetros por defecto por algoritmo (XGBoost se optimiza).",
            ],
        ),
        (
            "Fase 3 · Entrenamiento y validación",
            [
                "**Validación cruzada**: temporal de referencia (5 bloques) y anidada 5×3 con agrupación por estación para XGBoost.",
                "**Optimización de hiperparámetros**: Optuna (TPE, búsqueda bayesiana).",
                "**Criterio de parada**: early stopping en MLP y número de estimadores en árboles.",
                "**Modelo entrenado y ajustado**: selección del mejor por average precision en validación.",
            ],
        ),
        (
            "Fase 4 · Evaluación y resultados",
            [
                "**Evaluación única en test aislado**: la prueba (15 %) reservada no se toca durante el ajuste ni la selección.",
                "**Métricas**: AP, ROC-AUC, balanced accuracy, F1, recall, especificidad, Brier y ECE.",
                "**Pruebas estadísticas**: Friedman, Wilcoxon–Holm, McNemar, bootstrap pareado y DeLong.",
                "**Registro y reproducibilidad**: hash del dataset, semilla, configuración y resultado en `MLExperiment`.",
            ],
        ),
    ]
    for title, items in phases:
        st.markdown(
            f'<div style="border:1px solid #e3e9e5;border-left:4px solid #2f7d62;border-radius:6px;padding:.55rem .8rem;margin:.45rem 0;">'
            f'<div style="font-weight:700;color:#1f2923;font-size:.95rem;">{title}</div>'
            + "".join(f'<div style="font-size:.82rem;margin:.22rem 0;color:#334;">{i}</div>' for i in items)
            + "</div>",
            unsafe_allow_html=True,
        )
    st.caption("Inicio: diseño metodológico · Fin: conclusiones y resultados.")


def _render_result(exp: dict, result: dict) -> None:
    best = result["best_model"]
    m = result["best_metrics"]
    stats_payload = result["stats"]
    mc = stats_payload["mcnemar"]
    boot = stats_payload["bootstrap_ap_difference"]

    st.caption(
        f"Experimento **{exp['name']}** · {exp['created_at'][:19].replace('T', ' ')} UTC · "
        f"hash `{result['dataset']['hash'][:16]}` · {result['dataset']['train_rows']} entrenamiento / "
        f"{result['dataset'].get('val_rows', 0)} validación / {result['dataset']['test_rows']} prueba · {result['elapsed_seconds']} s"
    )
    ui.kpis(
        [
            {"label": "Modelo seleccionado", "value": _short_name(best), "hint": "mayor AP en validación"},
            {"label": "Average precision", "value": f"{m['average_precision']:.3f}", "hint": f"IC 95 % {m['ap_ci']['low']:.3f} – {m['ap_ci']['high']:.3f}"},
            {"label": "ROC-AUC", "value": f"{m['roc_auc']:.3f}", "hint": f"IC 95 % {m['auc_ci']['low']:.3f} – {m['auc_ci']['high']:.3f}"},
            {"label": "Balanced accuracy", "value": f"{m['balanced_accuracy']:.3f}", "hint": f"F1 {m['f1']:.3f} · F2 {m['f2']:.3f}"},
            {
                "label": f"McNemar · {_short_name(result['comparison']['name'])}",
                "value": f"{mc['p_value']:.3f}" if mc["p_value"] is not None else "—",
                "hint": f"{mc['n_discordant']} casos discordantes",
                "tone": "ok" if (mc["p_value"] or 1) < 0.05 else "ochre",
            },
            {
                "label": "Δ AP (bootstrap)",
                "value": f"{boot['mean_difference']:+.3f}" if boot["mean_difference"] is not None else "—",
                "hint": f"IC 95 % {boot['low']:+.3f} a {boot['high']:+.3f}" if boot["low"] is not None else "sin estimación",
                "tone": "ok" if boot["mean_difference"] is not None and boot["low"] > 0 else "ochre",
            },
        ]
    )

    rows = []
    ordered = sorted(result["models"].items(), key=lambda kv: kv[1]["metrics"]["average_precision"], reverse=True)
    for name, payload in ordered:
        x = payload["metrics"]
        cv = payload["cv"]["mean"]
        rows.append(
            {
                "modelo": name,
                "ap": x["average_precision"],
                "auc": x["roc_auc"],
                "bacc": x["balanced_accuracy"],
                "f1": x["f1"],
                "prec": x["precision"],
                "rec": x["recall"],
                "esp": x["specificity"],
                "brier": x["brier"],
                "ece": x["ece"],
                "t_train": (payload.get("timing") or {}).get("train_seconds"),
                "cv_ap": cv.get("average_precision"),
                "cv_std": payload["cv"]["std"].get("average_precision"),
            }
        )

    ui.table(
        rows,
        [
            {"key": "modelo", "label": "Modelo", "kind": "text"},
            {"key": "ap", "label": "AP", "kind": "number", "decimals": 3},
            {"key": "auc", "label": "ROC-AUC", "kind": "number", "decimals": 3},
            {"key": "bacc", "label": "Bal. acc.", "kind": "number", "decimals": 3},
            {"key": "f1", "label": "F1", "kind": "number", "decimals": 3},
            {"key": "rec", "label": "Recall", "kind": "number", "decimals": 3},
            {"key": "esp", "label": "Especificidad", "kind": "number", "decimals": 3},
            {"key": "brier", "label": "Brier", "kind": "number", "decimals": 3},
            {"key": "t_train", "label": "t. entrenamiento (s)", "kind": "number", "decimals": 1},
        ],
        export_columns=[
            {"key": "modelo", "label": "Modelo", "kind": "text"},
            {"key": "ap", "label": "Average precision", "kind": "number", "decimals": 4},
            {"key": "auc", "label": "ROC-AUC", "kind": "number", "decimals": 4},
            {"key": "bacc", "label": "Balanced accuracy", "kind": "number", "decimals": 4},
            {"key": "f1", "label": "F1", "kind": "number", "decimals": 4},
            {"key": "prec", "label": "Precisión", "kind": "number", "decimals": 4},
            {"key": "rec", "label": "Recall", "kind": "number", "decimals": 4},
            {"key": "esp", "label": "Especificidad", "kind": "number", "decimals": 4},
            {"key": "brier", "label": "Brier", "kind": "number", "decimals": 4},
            {"key": "ece", "label": "ECE", "kind": "number", "decimals": 4},
            {"key": "t_train", "label": "Tiempo de entrenamiento (s)", "kind": "number", "decimals": 2},
            {"key": "cv_ap", "label": "AP media en CV temporal", "kind": "number", "decimals": 4},
            {"key": "cv_std", "label": "Desv. AP en CV", "kind": "number", "decimals": 4},
        ],
        number=1,
        title="Comparación de los ocho modelos sobre el conjunto de prueba",
        source=f"Fuente: M08 · {result['dataset']['test_rows']} registros de prueba (15 % final) · umbral 0,50 · IC por bootstrap.",
        interpretation_data=result["interpretation"],
        key="ml-metrics",
    )

    learning = result.get("learning") or {}
    lc = learning.get("best_model_learning_curve")
    if lc:
        import plotly.graph_objects as go

        st.caption(f"Curva de aprendizaje del modelo seleccionado ({_short_name(best)}): AP por tamaño de entrenamiento.")
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=lc["train_sizes"], y=lc["train_ap_mean"], mode="lines+markers", name="Entrenamiento"))
        fig.add_trace(go.Scatter(x=lc["train_sizes"], y=lc["val_ap_mean"], mode="lines+markers", name="Validación"))
        fig.update_layout(xaxis_title="Tamaño de entrenamiento", yaxis_title="Average precision", margin=dict(l=40, r=20, t=30, b=40))
        st.plotly_chart(fig, use_container_width=True)

    selection = result.get("selection")
    if selection:
        st.caption(f"Selección multicriterio ({selection['method']}): puntuación ponderada sobre validación.")
        st.dataframe([{"modelo": k, "puntuación": v} for k, v in selection["scores"].items()])
        sens = "; ".join(f"{c['config']} → {c['top'][0]}" for c in selection.get("sensitivity", []))
        st.caption(f"Sensibilidad (top-1 por configuración de pesos): {sens}")

    error_analysis = result.get("error_analysis")
    if error_analysis:
        st.caption(
            f"Análisis de errores del modelo seleccionado: tasa {error_analysis['error_rate']:.3f} "
            f"({error_analysis['n_errors']} errores · FN {error_analysis['fn_rate']:.3f} · FP {error_analysis['fp_rate']:.3f})."
        )
        if error_analysis.get("by_station_top"):
            st.dataframe([{"estación": k, "tasa_error": v} for k, v in error_analysis["by_station_top"]])

    ui.figure("confusion", result, number=1, title="Matrices de confusión", source="Fuente: M08 · conjunto de prueba · umbral 0,50.", data=_short_interp("confusion", m, best), key="ml-cm")
    ui.figure("roc", result, number=2, title="Curvas ROC y AUC", source="Fuente: M08 · conjunto de prueba temporal.", data=_short_interp("roc", m, best), key="ml-roc")
    ui.figure("pr", result, number=3, title="Curvas precisión–exhaustividad", source="Fuente: M08 · línea punteada: prevalencia del conjunto.", data=_short_interp("pr", m, best), key="ml-pr")
    ui.figure("cv_box", result, number=4, title="Estabilidad en validación cruzada temporal", source="Fuente: M08 · 5 bloques temporales sobre el entrenamiento · el stacking no se reentrena en CV por costo.", data=_short_interp("cv", m, best), key="ml-cv")

    rows_stats = [
        {
            "prueba": "McNemar",
            "comparacion": f"{result['comparison']['name']} vs. regresión logística",
            "valor": f"{mc['a_only_correct']} / {mc['b_only_correct']}",
            "p": mc["p_value"],
        },
        {
            "prueba": "Bootstrap AP",
            "comparacion": result["comparison"]["name"] + " vs. regresión logística",
            "valor": f"Δ = {boot['mean_difference']:+.3f}" if boot["mean_difference"] is not None else "—",
            "p": boot["p_two_sided"],
        },
    ]
    fr = stats_payload.get("friedman")
    if fr:
        rows_stats.append({"prueba": "Friedman", "comparacion": f"{fr['models']} modelos × {fr['blocks']} folds", "valor": f"χ² = {fr['statistic']:.2f}", "p": fr["p_value"]})
    for row in stats_payload.get("wilcoxon", [])[:6]:
        rows_stats.append({"prueba": "Wilcoxon (Holm)", "comparacion": f"{row['a']} vs. {row['b']}", "valor": "rangos", "p": row["p_holm"]})
    dl = stats_payload.get("delong")
    if dl:
        rows_stats.append(
            {
                "prueba": "DeLong (AUC)",
                "comparacion": dl["comparison"],
                "valor": f"Δ = {dl['difference']:+.3f} (IC 95 % {dl['ci_low']:+.3f} a {dl['ci_high']:+.3f})",
                "p": dl["p_value"],
            }
        )

    ui.table(
        rows_stats,
        [
            {"key": "prueba", "label": "Prueba", "kind": "text"},
            {"key": "comparacion", "label": "Comparación", "kind": "text"},
            {"key": "valor", "label": "Estadístico", "kind": "text"},
            {"key": "p", "label": "p", "kind": "number", "decimals": 4},
        ],
        number=2,
        title="Pruebas estadísticas de la comparación",
        source="Fuente: M08 · α = 0,05 · McNemar exacto sobre predicciones pareadas · Holm para comparaciones múltiples.",
        interpretation_data={
            "resumen": f"La comparación principal es {result['comparison']['name']} frente a la regresión logística; el contraste de AP se estima por bootstrap pareado.",
            "hallazgos": [
                f"McNemar: p = {mc['p_value']:.3f}." if mc["p_value"] is not None else "McNemar no calculable: no hay casos discordantes.",
                f"Δ AP = {boot['mean_difference']:+.3f} (IC 95 % {boot['low']:+.3f} a {boot['high']:+.3f})." if boot["mean_difference"] is not None else "Sin estimación de Δ AP.",
                f"Friedman: p = {fr['p_value']:.3f} sobre {fr['blocks']} bloques." if fr else "Friedman no aplicable con los folds disponibles.",
            ],
            "significado": "Un p < 0,05 indica que las diferencias observadas son difíciles de explicar por azar si los modelos fueran equivalentes; no implica que la diferencia sea grande ni útil en operación.",
            "limitaciones": [
                "El conjunto de prueba es único y temporal; otra partición puede cambiar el orden.",
                "Las pruebas pareadas suponen el mismo conjunto para todos los modelos, lo que aquí se cumple.",
            ],
        },
        key="ml-stats",
    )

    shap = result.get("shap") or {}
    if shap.get("global"):
        ui.figure("shap", result, number=5, title="Explicabilidad global (SHAP)", source=f"Fuente: M08 · {shap.get('method')} sobre {shap.get('explained_model', 'el modelo')} · la explicación corresponde a ese modelo, no necesariamente al seleccionado.", data=_short_interp("shap", m, best), key="ml-shap")
        if shap.get("local"):
            rows_local = []
            for case in shap["local"]:
                for c in case["contributions"][:3]:
                    rows_local.append(
                        {
                            "caso": case["case"],
                            "prob": case["probability"],
                            "estacion": case["station"],
                            "mes": case["month"],
                            "variable": c["feature"],
                            "valor": "" if c["value"] is None else c["value"],
                            "shap": c["shap"],
                        }
                    )
            ui.table(
                rows_local,
                [
                    {"key": "caso", "label": "Caso", "kind": "text"},
                    {"key": "prob", "label": "Probabilidad", "kind": "number", "decimals": 3},
                    {"key": "estacion", "label": "Estación", "kind": "text"},
                    {"key": "variable", "label": "Variable", "kind": "text"},
                    {"key": "valor", "label": "Valor", "kind": "number", "decimals": 3},
                    {"key": "shap", "label": "SHAP", "kind": "number", "decimals": 4},
                ],
                number=3,
                title="Explicación local de tres casos (TP, FP y FN)",
                source="Fuente: M08 · contribuciones SHAP de las tres variables más influyentes en cada caso.",
                interpretation_data={
                    "resumen": "Cada fila muestra cuánto empujó una variable la probabilidad del modelo en un caso concreto, con su valor observado.",
                    "hallazgos": [
                        f"{len(shap['local'])} casos explicados: " + ", ".join(c["case"] for c in shap["local"]) + ".",
                        "El signo indica dirección: positivo aumenta la probabilidad de excedencia; negativo la reduce.",
                    ],
                    "significado": "La explicación local permite auditar una alerta concreta: qué variable y qué valor la motivaron.",
                    "limitaciones": ["SHAP explica el modelo, no el fenómeno ambiental.", "Los valores dependen de la muestra de explicación y del modelo explicado."],
                },
                key="ml-local",
            )

    explanations = result.get("explanations") or {}
    if explanations.get("permutation"):
        ui.figure(
            "permutation",
            result,
            number=6,
            title="Importancia por permutación",
            source="Fuente: M08 · 10 permutaciones sobre el conjunto de prueba · barras de error: desviación estándar.",
            data={
                "resumen": "Mide cuánto cae la average precision al mezclar una variable; las importantes son las que más la reducen.",
                "hallazgos": [f"Variable principal: {explanations['permutation'][0]['feature']}."],
                "significado": "Complementa a SHAP y es robusta a la escala; si una variable aparece importante en ambas, es señal consistente.",
                "limitaciones": ["Un valor negativo indica ruido o redundancia, no causalidad."],
            },
            key="ml-permutation",
        )
    if explanations.get("pdp"):
        ui.figure(
            "pdp",
            result,
            number=7,
            title="Dependence plots de las variables principales",
            source="Fuente: M08 · efecto marginal promedio de cada variable, suponiendo las demás fijas.",
            data={
                "resumen": "Cada curva muestra cómo cambia la probabilidad predicha al variar una variable y dejar las demás constantes.",
                "hallazgos": [f"{len(explanations['pdp'])} curvas generadas."],
                "significado": "Permite leer la dirección del efecto y detectar no linealidades.",
                "limitaciones": ["El PDP promedia efectos; con variables correlacionadas puede mostrar combinaciones poco realistas."],
            },
            key="ml-pdp",
        )

    st.caption(
        f"Orden de selección por AP: {' → '.join(result['ranking'])}. "
        f"Hiperparámetros de XGBoost elegidos con Optuna (CV anidada 5×3): {result['tuning']['best']}."
    )


def _short_interp(kind: str, metrics: dict, best: str) -> dict:
    if kind == "confusion":
        c = metrics["confusion"]
        return {
            "resumen": f"Matriz del modelo seleccionado ({best}): {c['tp']} verdaderos positivos, {c['fp']} falsos positivos, {c['fn']} falsos negativos y {c['tn']} verdaderos negativos.",
            "hallazgos": [f"Recall {metrics['recall']:.2f} y especificidad {metrics['specificity']:.2f}."],
            "significado": "Los falsos negativos son los casos que no se alertan: en gestión ambiental suelen ser el error más costoso.",
            "limitaciones": ["Umbral fijo 0,50; un umbral distinto cambia la matriz."],
        }
    if kind == "roc":
        return {
            "resumen": f"AUC del modelo seleccionado: {metrics['roc_auc']:.3f} (IC 95 % {metrics['auc_ci']['low']:.3f}–{metrics['auc_ci']['high']:.3f}).",
            "hallazgos": ["Todas las curvas superan ampliamente la diagonal de azar."],
            "significado": "El AUC mide la capacidad de ordenar casos con y sin excedencia; no fija un umbral operativo.",
            "limitaciones": ["Con clases desbalanceadas el AUC puede verse alto aunque la precisión sea baja; por eso se reporta AP."],
        }
    if kind == "pr":
        return {
            "resumen": f"AP = {metrics['average_precision']:.3f}: precisión promedio sobre todos los umbrales posibles.",
            "hallazgos": [f"Precisión {metrics['precision']:.2f} y exhaustividad {metrics['recall']:.2f} en el umbral elegido."],
            "significado": "La curva precisión–exhaustividad es la métrica adecuada cuando los positivos son escasos.",
            "limitaciones": ["La AP depende de la prevalencia del conjunto de prueba."],
        }
    if kind == "cv":
        return {
            "resumen": "Cada caja resume la AP de un modelo en los cinco bloques temporales de entrenamiento.",
            "hallazgos": ["Una caja amplia indica inestabilidad entre periodos."],
            "significado": "La validación temporal evita entrenar con el futuro y estima la variabilidad del desempeño.",
            "limitaciones": ["Los bloques no son independientes: comparten estaciones."],
        }
    return {
        "resumen": "Contribución media de cada variable a la probabilidad del modelo XGBoost.",
        "hallazgos": ["Las barras naranjas aumentan la probabilidad; las azules la reducen."],
        "significado": "Sirve para verificar que el modelo usa variables del dominio y no atajos artificiales.",
        "limitaciones": ["SHAP mide contribución al modelo, no causalidad."],
    }


def _registry(api) -> None:
    try:
        data = api.get("/api/ml/experiments", {"limit": 50})
    except Exception as exc:  # noqa: BLE001
        fail(exc)
        return
    if not data["items"]:
        ui.empty("Aún no hay experimentos registrados.")
        return
    rows = [
        {
            "fecha": (item["created_at"] or "")[:19].replace("T", " "),
            "nombre": item["name"],
            "estado": item["status"],
            "filas": item["n_rows"],
            "modelo": item.get("best_model") or "—",
            "ap": item.get("best_ap"),
            "auc": item.get("best_auc"),
            "hash": (item.get("dataset_hash") or "")[:10],
            "usuario": item.get("created_by") or "—",
        }
        for item in data["items"]
    ]
    ui.table(
        rows,
        [
            {"key": "fecha", "label": "Fecha (UTC)", "kind": "text"},
            {"key": "nombre", "label": "Experimento", "kind": "text"},
            {"key": "estado", "label": "Estado", "kind": "text"},
            {"key": "modelo", "label": "Mejor modelo", "kind": "text"},
            {"key": "ap", "label": "AP", "kind": "number", "decimals": 3},
            {"key": "auc", "label": "AUC", "kind": "number", "decimals": 3},
            {"key": "filas", "label": "Filas", "kind": "integer"},
            {"key": "usuario", "label": "Usuario", "kind": "text"},
        ],
        number=4,
        title=f"Experimentos registrados ({data['total']})",
        source="Fuente: M14 · el resultado completo y el hash del dataset quedan guardados para reproducir el experimento.",
        interpretation_data={
            "resumen": f"{data['total']} experimentos registrados; cada uno conserva configuración, semilla, hash del dataset y métricas.",
            "hallazgos": ["El mismo hash y la misma semilla deben reproducir las mismas métricas."],
            "significado": "El registro convierte el laboratorio en un historial auditable, no en una ejecución efímera.",
            "limitaciones": ["Los artefactos del modelo no se serializan todavía: se guardan métricas y configuración."],
        },
        key="ml-registry",
    )
    options = {f"{item['created_at'][:19]} · {item['name']}": item["id"] for item in data["items"] if item["status"] == "completed"}
    if options:
        choice = st.selectbox("Cargar un experimento", ["—"] + list(options), key="ml_load")
        load = st.button("Cargar resultados", disabled=choice == "—")
        if choice != "—" and load:
            try:
                full = api.get(f"/api/ml/experiments/{options[choice]}")
            except Exception as exc:  # noqa: BLE001
                fail(exc)
            else:
                st.session_state["ml_last"] = full
                st.rerun()
