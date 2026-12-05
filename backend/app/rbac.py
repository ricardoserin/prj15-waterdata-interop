"""Catálogo de permisos y asignación por defecto a roles.

Los permisos se identifican como `recurso:acción`. La asignación por defecto se carga con la semilla y
luego puede modificarse desde la API de roles (M01). Los permisos de módulos aún no implementados se
declaran desde ahora para que la matriz de roles sea estable entre hitos.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class PermissionDef:
    code: str
    module: str
    description: str


PERMISSIONS: tuple[PermissionDef, ...] = (
    PermissionDef("users:read", "M01", "Ver usuarios"),
    PermissionDef("users:manage", "M01", "Crear, editar, desactivar usuarios y restablecer credenciales"),
    PermissionDef("roles:read", "M01", "Ver roles y permisos"),
    PermissionDef("roles:manage", "M01", "Modificar permisos de roles"),
    PermissionDef("sources:read", "M02", "Consultar catálogo de fuentes"),
    PermissionDef("sources:write", "M02", "Registrar y editar fuentes"),
    PermissionDef("stations:read", "M02", "Consultar estaciones"),
    PermissionDef("stations:write", "M02", "Registrar y editar estaciones"),
    PermissionDef("data:read", "M04", "Consultar observaciones normalizadas"),
    PermissionDef("data:import", "M03", "Ejecutar conectores y cargas"),
    PermissionDef("quality:read", "M05", "Ver reportes de calidad"),
    PermissionDef("quality:manage", "M05", "Configurar reglas de calidad"),
    PermissionDef("lineage:read", "M06", "Consultar metadatos, versiones y linaje"),
    PermissionDef("eda:read", "M07", "Ejecutar y ver análisis exploratorio"),
    PermissionDef("ml:read", "M08", "Ver experimentos y modelos"),
    PermissionDef("ml:train", "M08", "Entrenar y registrar modelos"),
    PermissionDef("xai:read", "M09", "Ver explicaciones de modelos"),
    PermissionDef("dashboard:scientific", "M10", "Dashboard científico"),
    PermissionDef("dashboard:operational", "M10", "Dashboard operacional"),
    PermissionDef("dashboard:executive", "M10", "Dashboard gerencial"),
    PermissionDef("reports:generate", "M11", "Generar y exportar reportes"),
    PermissionDef("audit:read", "M12", "Consultar bitácora"),
    PermissionDef("audit:export", "M12", "Exportar bitácora"),
    PermissionDef("audit:verify", "M12", "Verificar integridad de la bitácora"),
    PermissionDef("admin:config", "M13", "Parámetros, umbrales, tareas y respaldos"),
    PermissionDef("alerts:read", "M15", "Ver alertas"),
    PermissionDef("alerts:manage", "M15", "Configurar y cerrar alertas"),
)

ALL_CODES = frozenset(p.code for p in PERMISSIONS)


@dataclass(frozen=True)
class RoleDef:
    code: str
    name: str
    description: str
    dashboard: str
    permissions: frozenset[str]


_READ_CATALOG = {"sources:read", "stations:read", "data:read"}

ROLES: tuple[RoleDef, ...] = (
    RoleDef("admin", "Administrador", "Administra usuarios, roles, configuración y respaldos", "admin", ALL_CODES),
    RoleDef(
        "investigador",
        "Investigador",
        "Diseña experimentos, analiza datos y produce reportes científicos",
        "scientific",
        frozenset(
            _READ_CATALOG
            | {"quality:read", "lineage:read", "eda:read", "ml:read", "ml:train", "xai:read"}
            | {"dashboard:scientific", "dashboard:operational", "reports:generate", "alerts:read"}
        ),
    ),
    RoleDef(
        "analista",
        "Analista ambiental",
        "Consulta tendencias, excedencias y explicaciones; genera reportes",
        "scientific",
        frozenset(
            _READ_CATALOG
            | {"quality:read", "lineage:read", "eda:read", "ml:read", "xai:read"}
            | {"dashboard:scientific", "dashboard:operational", "reports:generate", "alerts:read"}
        ),
    ),
    RoleDef(
        "operador",
        "Operador de datos",
        "Registra fuentes, ejecuta cargas y gestiona la calidad",
        "operational",
        frozenset(
            _READ_CATALOG
            | {"sources:write", "stations:write", "data:import", "quality:read", "quality:manage", "lineage:read"}
            | {"dashboard:operational", "alerts:read", "alerts:manage"}
        ),
    ),
    RoleDef(
        "auditor",
        "Auditor",
        "Revisa bitácora, integridad y trazabilidad; sin permisos de escritura",
        "audit",
        frozenset(
            _READ_CATALOG
            | {"users:read", "roles:read", "lineage:read", "quality:read", "ml:read"}
            | {"audit:read", "audit:export", "audit:verify", "dashboard:executive", "alerts:read"}
        ),
    ),
    RoleDef(
        "directivo",
        "Directivo",
        "Consulta indicadores agregados, alertas y reportes ejecutivos",
        "executive",
        frozenset(_READ_CATALOG | {"dashboard:executive", "dashboard:operational", "reports:generate", "alerts:read"}),
    ),
    RoleDef(
        "consulta",
        "Usuario de consulta",
        "Lectura del catálogo y de datos publicados",
        "executive",
        frozenset(_READ_CATALOG | {"dashboard:executive"}),
    ),
)

for _r in ROLES:
    _unknown = _r.permissions - ALL_CODES
    assert not _unknown, f"Permisos desconocidos en rol {_r.code}: {_unknown}"
