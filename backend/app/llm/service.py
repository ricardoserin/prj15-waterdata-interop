"""Servicio de lenguaje natural: redacción de interpretaciones y consultas guiadas.

Regla: el modelo **no calcula cifras ni escribe SQL**. Propone una consulta de una lista cerrada,
el backend la ejecuta y luego el modelo solo redacta a partir de los hechos devueltos.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.llm import client
from app.models import Alert, Observation, Source, Station, Variable
from app.services import catalog as catalog_svc
from app.services import dashboard as dash

INTENTS = {"summary", "exceedances", "timeseries", "observations", "sources", "alerts"}
SYSTEM_NARRATE = (
    "Eres un asistente científico del PRJ-15 (datos ambientales del Perú). Redacta en español claro, "
    "120 palabras como máximo, para una persona no especialista. Usa solo las cifras del contexto; no inventes "
    "valores ni referencias. No afirmes causalidad. Si el contexto indica datos sintéticos, dilo en una frase. "
    "Estructura: qué se observa, por qué importa y una precaución."
)
SYSTEM_PLAN = (
    "Convierte la pregunta del usuario en una consulta permitida. Responde SOLO con un objeto JSON, sin texto "
    'adicional, con las claves: intent ("summary"|"exceedances"|"timeseries"|"observations"|"sources"|"alerts"), '
    'variable (código o null), station (código o null), basin (texto o null), origin ("all"|"synthetic"|"real"), '
    "months (entero 1-120), reason (frase corta). No inventes códigos: si no estás seguro, usa null."
)
SYSTEM_ANSWER = (
    "Responde la pregunta usando únicamente los hechos del JSON. Español claro, 110 palabras como máximo. "
    "Incluye las cifras relevantes con su unidad. No inventes datos ni causas. Si los hechos no alcanzan, dilo."
)


def narrate(context: dict, kind: str = "figura", provider: str = "auto") -> dict:
    payload = {"kind": kind, **context}
    user = json.dumps(payload, ensure_ascii=False, default=str)[:6000]
    reply = client.complete(SYSTEM_NARRATE, user, provider=provider)
    return {"text": reply.text, "kind": kind, **reply.meta()}


def _parse_json(text: str) -> dict:
    cleaned = re.sub(r"```(?:json)?", "", text).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("El modelo no devolvió JSON.")
    return json.loads(cleaned[start : end + 1])


def _safe_plan(db: Session, raw: dict) -> dict:
    intent = str(raw.get("intent") or "summary").lower()
    if intent not in INTENTS:
        intent = "summary"
    variable = (raw.get("variable") or "").strip().upper() or None
    if variable and db.execute(select(Variable.id).where(Variable.code == variable)).first() is None:
        variable = None
    station = (raw.get("station") or "").strip().upper() or None
    if station and db.execute(select(Station.id).where(Station.code == station)).first() is None:
        station = None
    basin = (raw.get("basin") or "").strip() or None
    origin = str(raw.get("origin") or "all").lower()
    if origin not in ("all", "synthetic", "real"):
        origin = "all"
    try:
        months = int(raw.get("months") or 12)
    except (TypeError, ValueError):
        months = 12
    months = max(1, min(months, 120))
    return {
        "intent": intent,
        "variable": variable,
        "station": station,
        "basin": basin,
        "origin": origin,
        "months": months,
        "reason": str(raw.get("reason") or "")[:160],
    }


def _execute(db: Session, plan: dict) -> tuple[dict, list[dict], list[str]]:
    filters = dash.Filters(
        origin=plan["origin"],
        basin=plan["basin"],
        date_from=datetime.now(UTC) - timedelta(days=30 * plan["months"]),
    )
    intent = plan["intent"]

    if intent == "summary":
        summary = dash.summary(db, filters)
        k = summary["kpis"]
        facts = {
            "observaciones": k["observations"],
            "estaciones": k["stations"],
            "fuentes": k["sources"],
            "fuentes_verificadas": k["sources_verified"],
            "completitud_metadatos": k["metadata_completeness"],
            "tasa_excedencia": k["exceedance_rate"],
            "periodo": [str(k["period_start"])[:10], str(k["period_end"])[:10]],
        }
        columns = ["Indicador", "Valor"]
        rows = [
            {"Indicador": "Observaciones", "Valor": f"{k['observations']:,}"},
            {"Indicador": "Estaciones", "Valor": k["stations"]},
            {"Indicador": "Fuentes verificadas", "Valor": f"{k['sources_verified']}/{k['sources']}"},
            {"Indicador": "Completitud de metadatos", "Valor": f"{(k['metadata_completeness'] or 0) * 100:.0f} %"},
            {"Indicador": "Excedencias ECA", "Valor": f"{(k['exceedance_rate'] or 0) * 100:.1f} %"},
        ]
        return facts, rows, columns

    if intent == "exceedances":
        data = dash.exceedances(db, filters)
        rows = [
            {"Parámetro": r["name"], "Unidad": r["unit"], "Registros": r["n"], "Excedencias": r["exceedances"], "Tasa %": round(r["rate"] * 100, 1)}
            for r in data["rows"][:8]
        ]
        facts = {"parametros": [{"parametro": r["name"], "tasa": r["rate"], "n": r["n"]} for r in data["rows"][:8]]}
        return facts, rows, list(rows[0].keys()) if rows else ["Parámetro"]

    if intent == "timeseries":
        code = plan["variable"] or "DBO5"
        data = dash.timeseries(db, filters, code, plan["station"])
        if data is None:
            raise ValueError(f"La variable {code} no existe.")
        points = data["points"][-12:]
        rows = [{"Mes": p["month"], "Media": round(p["mean"], 3), "Mín": round(p["min"], 3), "Máx": round(p["max"], 3)} for p in points]
        facts = {
            "variable": data["variable"]["name"],
            "unidad": data["variable"]["canonical_unit"],
            "tendencia": data.get("trend"),
            "ultimos_meses": [{"mes": p["month"], "media": p["mean"]} for p in points[-6:]],
        }
        return facts, rows, ["Mes", "Media", "Mín", "Máx"]

    if intent == "observations":
        stmt = (
            select(Observation.observed_at, Station.code, Variable.code, Observation.value, Variable.canonical_unit)
            .join(Station, Observation.station_id == Station.id)
            .join(Variable, Observation.variable_id == Variable.id)
        )
        if plan["station"]:
            stmt = stmt.where(Station.code == plan["station"])
        if plan["variable"]:
            stmt = stmt.where(Variable.code == plan["variable"])
        if plan["origin"] != "all":
            stmt = stmt.where(Observation.is_synthetic.is_(plan["origin"] == "synthetic"))
        records = db.execute(stmt.order_by(desc(Observation.observed_at)).limit(15)).all()
        rows = [
            {"Fecha": r[0].strftime("%Y-%m-%d"), "Estación": r[1], "Variable": r[2], "Valor": r[3], "Unidad": r[4]}
            for r in records
        ]
        facts = {"ultimos_registros": rows[:8]}
        return facts, rows, ["Fecha", "Estación", "Variable", "Valor", "Unidad"]

    if intent == "sources":
        sources = db.execute(select(Source).order_by(Source.code)).scalars().all()
        rows = [
            {
                "Código": s.code,
                "Fuente": s.name,
                "Verificación": s.verification_status,
                "Completitud %": round(catalog_svc.metadata_completeness(s) * 100, 1),
            }
            for s in sources
        ]
        facts = {"fuentes": rows}
        return facts, rows, ["Código", "Fuente", "Verificación", "Completitud %"]

    alerts = db.execute(select(Alert).where(Alert.status == "open").order_by(Alert.created_at.desc()).limit(10)).scalars().all()
    rows = [{"Severidad": a.severity, "Título": a.title, "Estado": a.status} for a in alerts]
    facts = {"alertas_abiertas": [{"severidad": a.severity, "titulo": a.title} for a in alerts]}
    return facts, rows, ["Severidad", "Título", "Estado"]


def ask(db: Session, question: str, provider: str = "auto") -> dict:
    question = question.strip()[:500]
    if not question:
        raise ValueError("La pregunta está vacía.")
    plan_reply = client.complete(SYSTEM_PLAN, question, max_tokens=200, provider=provider)
    try:
        plan = _safe_plan(db, _parse_json(plan_reply.text))
    except (ValueError, json.JSONDecodeError):
        plan = _safe_plan(db, {"intent": "summary", "reason": "plan no interpretable"})

    facts, rows, columns = _execute(db, plan)
    used_fallback = False
    answer_reply = None
    try:
        answer_reply = client.complete(
            SYSTEM_ANSWER,
            json.dumps({"pregunta": question, "hechos": facts}, ensure_ascii=False, default=str)[:6000],
            max_tokens=350,
            provider=provider,
        )
        answer = answer_reply.text
    except client.LLMError:
        used_fallback = True
        answer = _fallback(plan, facts)

    return {
        "answer": answer,
        "plan": plan,
        "table": {"columns": columns, "rows": rows},
        "used_fallback": used_fallback,
        "provider": (answer_reply or plan_reply).provider,
        "model": (answer_reply or plan_reply).model,
        "latency_ms": plan_reply.latency_ms + (answer_reply.latency_ms if answer_reply else 0),
    }


def _fallback(plan: dict, facts: dict) -> str:
    if plan["intent"] == "summary":
        return (
            f"En los últimos {plan['months']} meses hay {facts['observaciones']:,} observaciones de "
            f"{facts['estaciones']} estaciones; la tasa de excedencia es del "
            f"{(facts['tasa_excedencia'] or 0) * 100:.1f} %."
        )
    if plan["intent"] == "exceedances":
        top = facts["parametros"][0] if facts.get("parametros") else None
        return f"El parámetro con mayor proporción de excedencias es {top['parametro']} con {top['tasa'] * 100:.1f} %." if top else "No hay excedencias."
    return "Los datos solicitados están en la tabla adjunta."
