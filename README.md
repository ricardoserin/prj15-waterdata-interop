# Interop Ambiental — PRJ-15

Infraestructura interoperable de datos ambientales con IA explicable.
Pregunta de investigación: *¿una arquitectura interoperable con metadatos y control de calidad mejora la integración y reproducibilidad de los análisis ambientales frente a un flujo de trabajo manual?*

**Estado:** hitos **H1–H6 entregados** (plataforma completa): backend FastAPI + PostgreSQL/PostGIS, interfaz Streamlit, laboratorio de IA con siete modelos y carga de datos reales (GEMStat/OEFA). Ver [plan por hitos](docs/02-plan-hitos.md) y [matriz de cumplimiento](docs/07-matriz-cumplimiento.md).

> **Datos.** La semilla incluye datos SINTÉTICOS (marcados con `is_synthetic`, datasets `[SINTÉTICO]`, estaciones `SYN-`) para demostrar el sistema; no constituyen evidencia científica. Además, dos scripts cargan datos REALES: GEMStat (Croacia · BOD) y OEFA (Perú · EAE).

## Qué incluye H1

| Módulo | Implementado en H1 |
|---|---|
| M01 Autenticación y RBAC | Login, refresh rotativo en cookie httpOnly con detección de reutilización, cierre de sesión, recuperación por correo, bloqueo por intentos, contraseñas temporales, 7 roles y 27 permisos editables |
| M02 Catálogo de fuentes | SINIA, SENAMHI, ANA y GBIF con ficha de metadatos, completitud, búsqueda y edición; estaciones con geometría PostGIS |
| M04 Datos normalizados | Consulta de observaciones con valor original y normalizado, versión de dataset y marca de origen |
| M10 Dashboard | Indicadores de infraestructura, mapa de estaciones, excedencias ECA con IC 95 %, serie mensual con tendencia; filtros por origen, cuenca y periodo |
| M11 Exportación (H1 ampliado) | Figuras del panorama (mapa, barras, serie temporal) a SVG vectorial o PNG ×3 con interpretación; mapa también a GeoJSON; todas las tablas visibles a XLSX con hojas de datos, interpretación y metadatos; CSV adicional |
| M12 Bitácora | Eventos con request/correlation id, usuario y rol, inicio y fin, cambios sin secretos; inmutable por trigger; cadena SHA-256 verificable; filtros y CSV |

Lo pendiente por hito está en [docs/02-plan-hitos.md](docs/02-plan-hitos.md).

Para los ajustes de exportación y explicabilidad consulte [verificación y cobertura](docs/03-exportabilidad-explicabilidad.md).

## Inicio rápido con Docker

Requisitos: Docker 24+ con Compose v2.

```bash
cp .env.example .env        # ajuste POSTGRES_PASSWORD y JWT_SECRET
docker compose up -d --build
```

Abra <http://localhost:8080>. El primer arranque aplica migraciones y carga la semilla (unos 10 s).
API y documentación OpenAPI: <http://localhost:8080/api/docs>.

Cuentas de demostración (contraseña = `DEMO_PASSWORD`, por defecto `Interop#2026`):

| Usuario | Rol | Qué puede hacer |
|---|---|---|
| `admin` | Administrador | Todo, incluidos usuarios, roles y bitácora |
| `investigador` | Investigador | Panorama, catálogo, datos, EDA, laboratorio de IA (entrenar modelos) e informes científicos |
| `analista` | Analista ambiental | Panorama, catálogo y datos |
| `operador` | Operador de datos | Registrar y editar fuentes |
| `auditor` | Auditor | Bitácora, verificación de integridad, exportación; sin escritura |
| `directivo` | Directivo | Panorama y lectura de catálogo |
| `consulta` | Usuario de consulta | Lectura de catálogo, datos y panorama |

Para producción: `ENVIRONMENT=production`, un `JWT_SECRET` propio, `REFRESH_COOKIE_SECURE=true` detrás de HTTPS, `EMAIL_BACKEND=smtp`, `VITE_SHOW_DEMO_USERS=false` y cambiar o desactivar las cuentas demo.

## Interfaz Streamlit (prompt v2)

El prompt de la segunda versión exige frontend en Streamlit. Esa interfaz corre en <http://localhost:8501> y consume la misma API que el frontend React: no accede a PostgreSQL y no duplica reglas de negocio.

| Página | Qué muestra |
|---|---|
| Panorama | KPIs, mapa de estaciones, excedencias ECA con IC 95 %, serie mensual con tendencia y estacionalidad |
| Catálogo | Fuentes con completitud de metadatos, ficha editable y estaciones |
| EDA | Descriptivos, faltantes, duplicados, atípicos (1,5 × IQR), histograma y matriz de Spearman |
| Laboratorio IA | Siete modelos (LR, RF, XGBoost, SVM, MLP + soft voting y stacking), CV temporal y anidada 5×3 (Optuna), DeLong, calibración, SHAP/PDP/permutación, inferencia con severidad y búsqueda Optuna en vivo |
| Ingesta | Carga de CSV/XLSX/JSON/GeoJSON con mapeo, normalización y hallazgos de calidad |
| Reportes | Informes operacional, gerencial, científico y de auditoría en PDF, Word y Excel, con figuras e interpretación |
| Alertas | Reglas de calidad, excedencias y fuentes; reconocer y cerrar con nota |
| Asistente | Consulta en lenguaje natural (OpenAI/Gemini); opcional, sin claves no aparece |
| Administración | Parámetros auditados, estado del sistema y bandeja de correo |
| Observaciones | Consulta filtrada y paginada con valor normalizado y original |
| Usuarios y roles | Cuentas, bloqueos, contraseñas temporales y matriz de permisos |
| Bitácora | Eventos por módulo, verificación de la cadena SHA-256 y exportación CSV |
| Mi cuenta | Permisos efectivos y cambio de contraseña |

Cada figura se descarga en PNG 600 dpi, SVG y PDF; cada tabla, en XLSX con hojas `Datos`, `Interpretación` y `Metadatos`. Toda figura y tabla lleva su interpretación y explicabilidad al pie.

```bash
docker compose up -d --build          # incluye el servicio app
docker compose exec app python -m pytest tests -q   # 41 pruebas
```

Decisiones y límites: [ADR-001](docs/06-adr-001-streamlit.md). Evidencias: [H1 Streamlit](docs/evidencias/H1-streamlit.md), [H2 Ingesta](docs/evidencias/H2-ingesta.md), [H3 EDA](docs/evidencias/H3-eda.md), [H4 Laboratorio IA](docs/evidencias/H4-laboratorio-ia.md), [H5 Informes](docs/evidencias/H5-informes.md), [H5b Alertas y administración](docs/evidencias/H5b-alertas-admin.md) y [H6 Despliegue](docs/evidencias/H6-despliegue.md). Informe integrador: [CRISP-DM](docs/08-informe-crisp-dm.md). Modelos de lenguaje: [Integración LLM](docs/09-integracion-llm.md).

## Datos reales (opcional)

La semilla arranca con datos sintéticos. Para cargar datos reales hay dos scripts idempotentes (dentro del contenedor):

```bash
docker compose exec backend python scripts/load_gemstat.py   # GEMSTAT-CRO-BOD · Croacia · BOD mensual · 52 estaciones · CC BY 4.0
docker compose exec backend python scripts/load_oefa.py      # OEFA-AGUA-EAE · Perú · EAE · 299 puntos · 3 675 observaciones
```

Los datos preparados viven en `backend/scripts/data/` y se generan con `datasets/prepare_gemstat_croatia.py` y `datasets/prepare_oefa.py` a partir de fuentes públicas (Zenodo GEMStat v3 y datosabiertos.gob.pe/OEFA).

## Desarrollo local sin Docker

Requisitos: Python 3.13, Node 22, PostgreSQL 16 con PostGIS 3.4.

```bash
# Base de datos (como superusuario de PostgreSQL)
createuser -P interop            # contraseña: interop
createdb -O interop interop && psql -d interop -c "CREATE EXTENSION postgis"
createdb -O interop interop_test && psql -d interop_test -c "CREATE EXTENSION postgis"

# Backend
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://interop:interop@localhost:5432/interop
alembic upgrade head && python -m app.seed.run
uvicorn app.main:app --reload --port 8000

# Frontend (otra terminal)
cd frontend && npm ci && npm run dev    # http://localhost:5173, proxy /api → :8000
```

## Pruebas

```bash
cd backend && python -m pytest                 # 140 pruebas contra PostgreSQL/PostGIS (usa interop_test)
cd frontend && npm test                        # 19 pruebas de componentes y lógica
pip install playwright && E2E_BASE_URL=http://localhost:8080 python -m pytest e2e   # 5 pruebas de navegador
```

Las pruebas de backend ejecutan `downgrade base` y `upgrade head` al iniciar, por lo que borran la base `interop_test`. `TEST_DATABASE_URL` permite apuntar a otra base; el nombre debe contener `test`.

## Variables de entorno

Todas están documentadas en [.env.example](.env.example). Las más relevantes:

| Variable | Uso |
|---|---|
| `JWT_SECRET` | Firma de tokens de acceso. Obligatoria en producción |
| `AUDIT_READS` | `sensitive` (por defecto) o `all` para registrar también toda consulta GET |
| `SEED_ON_START` | Carga idempotente de roles, usuarios demo, catálogo y datos sintéticos |
| `SEED_RANDOM_STATE` | Semilla del generador; misma semilla, mismo checksum |
| `EMAIL_BACKEND` | `outbox` guarda los correos en la tabla `email_outbox` (visible en `/api/admin/outbox`); `smtp` los envía |

## Operación

```bash
docker compose exec backend python -m app.seed.run --reset-synthetic   # regenerar datos sintéticos
docker compose exec backend alembic upgrade head                       # aplicar migraciones nuevas
docker compose exec db pg_dump -U interop -Fc interop > respaldo.dump   # respaldo manual (automatización en H5)
```

Salud: `GET /api/health` (proceso) y `GET /api/health/ready` (base de datos, versión de PostGIS y migración). Los logs del backend son JSON con `request_id` y `correlation_id`; el mismo `X-Request-ID` aparece en la respuesta HTTP y en la bitácora.

## Estructura

```
backend/            FastAPI · SQLAlchemy 2 · Alembic
  app/api/          routers, dependencias (auth, permisos, auditoría) y middleware
  app/services/     reglas de negocio: auth, auditoría, catálogo, dashboard, interpretaciones
  app/models/       modelo de datos
  app/seed/         catálogo inicial y generador sintético reproducible
  app/ml/           dataset, entrenamiento, inferencia, optimización Optuna y registro de experimentos
  app/ingest/       parseo, normalización y reglas de calidad de archivos
  app/reports/      contenido, figuras y renderizadores PDF, DOCX y XLSX
  app/llm/          cliente OpenAI/Gemini, redacción y consulta guiada
  alembic/          migraciones (0001–0007, incluye triggers de la bitácora)
  scripts/          cargas de datos reales (GEMStat, OEFA), sondeo y selftest
  tests/            pytest contra PostgreSQL/PostGIS
app/                Streamlit · matplotlib · openpyxl
  core/             cliente API, estado de sesión, componentes y exportaciones
  views/            Panorama, Catálogo, EDA, Laboratorio IA, Reportes, Ingesta, Observaciones, Usuarios, Bitácora, Alertas, Administración, Cuenta
  tests/            pytest: exportación, figuras y humo de la aplicación
frontend/           React 19 · TypeScript · Vite · ECharts · Leaflet
  src/pages/        Panorama, Catálogo, Observaciones, Usuarios y roles, Bitácora, Cuenta
  src/components/   Figure/Caption (interpretación obligatoria), DataTable (exportación), Chart
e2e/                pruebas de navegador (Playwright)
datasets/           preparación de datos reales (GEMStat Croacia, OEFA) y archivo GEMStat v3
docs/               síntesis H0, arquitectura, plan, ADR, manuales y evidencias
```

## Documentación

- [Manual de instalación](docs/manual-instalacion.md) · [Manual de usuario](docs/manual-usuario.md) · [Manual de administrador](docs/manual-administrador.md)
- [Matriz de cumplimiento](docs/07-matriz-cumplimiento.md) · [Informe CRISP-DM](docs/08-informe-crisp-dm.md)

- [H0 · Síntesis de requisitos, hipótesis, KPIs, riesgos y supuestos](docs/00-sintesis-requisitos.md)
- [Arquitectura: componentes, despliegue, modelo ER, flujo de datos, decisiones](docs/01-arquitectura.md)
- [Plan por hitos CRISP-DM](docs/02-plan-hitos.md)
- [Evidencias de H1](docs/evidencias/H1.md)

## Limitaciones conocidas

- Las fuentes institucionales peruanas (SINIA, SENAMHI, ANA) no tienen aún acceso verificado por API; la integración real se resuelve por archivo (GEMStat y OEFA ya se cargan por script).
- El ajuste anidado de hiperparámetros con Optuna cubre solo XGBoost; los demás modelos usan parámetros fijos.
- Los entrenamientos y las búsquedas Optuna corren en hilos del backend (sin cola de tareas externa).
- Un solo nodo de base y un solo proceso de aplicación; sin alta disponibilidad ni TLS probado en servidor real.
- No se ha ejecutado el experimento formal manual vs. infraestructura con participantes (requiere operadores midiendo el mismo flujo).
- Recomendación de seguridad para producción: separar el usuario dueño del esquema (migraciones) del usuario de la aplicación y conceder a este último solo `INSERT, SELECT` sobre `audit_event`.
