# Humo de navegación: recorre todas las páginas con el rol administrador y comprueba RBAC.
from __future__ import annotations

import sys

from playwright.sync_api import sync_playwright

BASE = "http://app:8501"
PAGES = [
    ("Panorama", "Panorama de la infraestructura"),
    ("Catálogo", "Fuentes, metadatos y estaciones"),
    ("EDA", "Exploración de los datos normalizados"),
    ("Laboratorio IA", "Excedencia futura de DBO"),
    ("Reportes", "Reportes operacionales, de gestión y científicos"),
    ("Ingesta", "Carga de archivos y control de calidad"),
    ("Observaciones", "Observaciones"),
    ("Usuarios y roles", "Usuarios, roles y permisos"),
    ("Bitácora", "Bitácora de operaciones"),
    ("Alertas", "Alertas operativas"),
    ("Administración", "Parámetros y estado del sistema"),
    ("Mi cuenta", "Mi cuenta"),
]


def login(page, user: str, password: str) -> None:
    page.goto(BASE, wait_until="domcontentloaded")
    page.wait_for_selector("text=Datos ambientales que se pueden comparar", timeout=60_000)
    page.locator('input[autocomplete="username"]').fill(user)
    page.locator('input[type="password"]').first.fill(password)
    page.get_by_role("button", name="Ingresar").click()
    page.wait_for_selector("text=Panorama de la infraestructura", timeout=120_000)


def main(password: str) -> None:
    failures = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_context(viewport={"width": 1500, "height": 1000}).new_page()
        login(page, "admin", password)
        for link, heading in PAGES:
            page.get_by_role("link", name=link).click()
            try:
                page.wait_for_selector(f"text={heading}", timeout=60_000)
                page.wait_for_timeout(1200)
                errors = page.get_by_text("Error inesperado").count()
                status = "PASS" if errors == 0 else "FAIL (error en página)"
                if errors:
                    failures += 1
            except Exception as exc:  # noqa: BLE001
                status = f"FAIL ({type(exc).__name__})"
                failures += 1
            print(f"{status:28s} {link}")

        # RBAC: el rol de consulta no debe ver Ingesta, Usuarios, Bitácora ni Reportes.
        page.get_by_role("button", name="Cerrar sesión").first.click()
        page.wait_for_selector("text=Datos ambientales que se pueden comparar", timeout=60_000)
        login(page, "consulta", password)
        restricted = ["Ingesta", "Usuarios y roles", "Bitácora", "Reportes", "Laboratorio IA", "Alertas", "Administración"]
        for link in restricted:
            visible = page.get_by_role("link", name=link).count()
            status = "PASS" if visible == 0 else "FAIL (enlace visible)"
            if visible:
                failures += 1
            print(f"{status:28s} oculto para consulta: {link}")

        # El acceso directo por URL tampoco debe renderizar el módulo.
        page.goto(BASE + "/ingesta", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        body = page.inner_text("body")
        ok = "Carga de archivos y control de calidad" not in body
        print(f"{'PASS' if ok else 'FAIL':28s} /ingesta no renderiza para consulta")
        failures += 0 if ok else 1

        browser.close()
    print(f"\n{'OK' if failures == 0 else 'CON FALLOS'} · {len(PAGES)} páginas · {failures} fallos")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "Interop#2026")
