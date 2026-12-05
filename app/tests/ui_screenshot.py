# Captura de pantalla de la aplicación para verificación visual (no forma parte del runtime).
from __future__ import annotations

import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("APP_BASE", "http://app:8501")
USER = os.environ.get("DEMO_USER", "admin")
PASSWORD = os.environ.get("DEMO_PASSWORD", "Interop#2026")


def main(out_dir: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        context = browser.new_context(viewport={"width": 1500, "height": 1000}, device_scale_factor=1)
        page = context.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_selector("text=Datos ambientales que se pueden comparar", timeout=60_000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(out / "01-ingreso.png"))

        page.locator('input[autocomplete="username"]').fill(USER)
        page.locator('input[type="password"]').first.fill(PASSWORD)
        page.get_by_role("button", name="Ingresar").click()

        page.wait_for_selector("text=Panorama de la infraestructura", timeout=120_000)
        page.wait_for_timeout(6000)
        page.screenshot(path=str(out / "02-panorama.png"))

        page.mouse.wheel(0, 1100)
        page.wait_for_timeout(1200)
        page.screenshot(path=str(out / "03-panorama-figuras.png"))

        page.mouse.wheel(0, 1400)
        page.wait_for_timeout(1200)
        page.screenshot(path=str(out / "04-panorama-serie.png"))

        page.get_by_role("link", name="Catálogo").click()
        page.wait_for_selector("text=Fuentes, metadatos y estaciones", timeout=60_000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(out / "05-catalogo.png"))

        page.get_by_role("link", name="Bitácora").click()
        page.wait_for_selector("text=Bitácora de operaciones", timeout=60_000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(out / "06-bitacora.png"))

        page.get_by_role("link", name="Usuarios y roles").click()
        page.wait_for_selector("text=Usuarios, roles y permisos", timeout=60_000)
        page.wait_for_timeout(2000)
        page.screenshot(path=str(out / "07-usuarios.png"))

        page.get_by_role("link", name="Observaciones").click()
        page.wait_for_selector("text=Observaciones", timeout=60_000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(out / "08-observaciones.png"))

        page.get_by_role("link", name="EDA").click()
        page.wait_for_selector("text=Exploración de los datos normalizados", timeout=90_000)
        page.wait_for_timeout(4000)
        page.screenshot(path=str(out / "09-eda.png"))

        page.mouse.wheel(0, 1200)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(out / "10-eda-figuras.png"))

        context.close()
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "shots")
