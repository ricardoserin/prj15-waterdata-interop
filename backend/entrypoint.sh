#!/bin/sh
# Arranque: espera a PostgreSQL, aplica migraciones, carga semilla (opcional, idempotente) y ejecuta el comando.
set -e

python - <<'PY'
import sys, time
from sqlalchemy import create_engine, text
from app.core.config import get_settings

url = get_settings().database_url
for attempt in range(60):
    try:
        with create_engine(url).connect() as c:
            c.execute(text("SELECT 1"))
        print("Base de datos disponible", flush=True)
        break
    except Exception as exc:  # noqa: BLE001
        print(f"Esperando base de datos ({attempt + 1}/60): {type(exc).__name__}", flush=True)
        time.sleep(2)
else:
    sys.exit("La base de datos no respondió a tiempo")
PY

alembic upgrade head

if [ "${SEED_ON_START:-false}" = "true" ]; then
  python -m app.seed.run
fi

exec "$@"
