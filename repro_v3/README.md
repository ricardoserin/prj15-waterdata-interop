# Repro v3 — re-ejecución con protocolo limpio (artículo PRJ-15)

Scripts y salidas que regeneran los resultados de modelado del artículo con el protocolo limpio
(purga de etiquetas que cruzan el corte + preprocesamiento calculado solo con el entrenamiento +
Optuna con 30 ensayos por pliegue). Corresponden a la corrección de `backend/app/ml/dataset.py`
(parámetro `split_cutoff`).

## Requisitos

- PostgreSQL 16 con la base `interop` (usuario `interop`) y el esquema `verify_fon`
  (esquema limpio preparado por las cargas del proyecto; ver scripts de carga en `backend/scripts/`).
- Python 3.12 con: numpy, pandas, scipy, scikit-learn 1.9.x, xgboost 3.4.x, lightgbm 4.7.x,
  optuna 5.1.x (ver `backend/requirements.txt`). En la máquina de desarrollo se usó el directorio
  `_extras/pylibs` (se añade a `sys.path` si existe).
- Ejecutar desde la raíz del repositorio con `PYTHONPATH=backend`.

## Comandos (en orden)

1. Partición temporal principal (Tabla 7, §3.5):
   `python repro_v3/rerun_main_v3.py`
2. Origen móvil por año (Tabla 8, Tabla A2, §3.6):
   `python repro_v3/r3_rolling.py`
3. Validación cruzada por estación y variante sin altitud (Tabla 8, columna «Por estación»):
   `python repro_v3/rerun_robust_spatial.py` y `rerun_noalt.py`
4. Sensibilidad al umbral GEMStat 4/6 mg/L (§3.5):
   `python repro_v3/r6_threshold_sensitivity.py`
5. Banco de pruebas independiente de ingesta (§3.2):
   `python repro_v3/testbench_independent.py`
6. Figura 5 (curvas PR y origen móvil): `python repro_v3/make_fig5_v3.py`

Las salidas se escriben en `repro_v3/outputs/` (las incluidas en este paquete
corresponden a la ejecución del 08/12/2026, semilla 20251107).

## Correspondencia artículo ↔ salidas

- Tabla 7 y §3.5 → `main_v3_syn.json`, `main_v3_gem.json` (modelos, líneas base, pares ΔAP,
  DeLong, McNemar, hiperparámetros).
- Tabla 8, Tabla A2 y §3.6 → `robust_v3_syn.json`, `robust_v3_gem.json` (origen móvil) y
  `spatial_noalt.json` (CV por estación sin altitud).
- §3.5 sensibilidad al umbral → `threshold_sensitivity_v3.json`.
- §3.7 (Fig. 6B) → `xgb_gain_gem_v3.json`.
- Figura 5 (paneles A/B) → `baselines_curves.json` + `main_v3_*.json`.
