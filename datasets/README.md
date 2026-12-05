# Datos

Scripts de preparación de los datos reales usados por la plataforma. Los CSV ya procesados viven en `backend/scripts/data/`.

## Scripts

- `prepare_gemstat_croatia.py` — procesa GEMStat (GFQA v3, Croacia) y genera `gemstat_croatia_obs.csv` / `gemstat_croatia_stations.csv`.
- `prepare_oefa.py` — procesa los monitoreos del OEFA (evaluaciones ambientales tempranas) y genera `oefa_agua_obs.csv` / `oefa_agua_stations.csv`.

## Datos crudos (no versionados)

Los archivos fuente crudos no se incluyen en el repositorio (son grandes y públicos). Descárgalos y colócalos en esta carpeta antes de ejecutar los scripts:

- **GEMStat GFQA v3**: https://doi.org/10.5281/zenodo.18459694 (CC BY 4.0)
- **OEFA**: https://www.datosabiertos.gob.pe/dataset/resultados-de-los-monitoreos-del-componente-ambiental-agua-en-las-evaluaciones-ambientales-1

## Diccionario y metadatos (OEFA)

- `DiccionarioDatos_Monitoreos_AGUA_EVALUACION_TEMPRANA.xlsx`
- `Metadatos_Monitoreos_AGUA_EVALUACION_TEMPRANA.docx`
