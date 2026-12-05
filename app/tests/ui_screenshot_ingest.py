# Captura de la página de ingesta con una carga real de archivo.
from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://app:8501"


def main(out_dir: str, csv_path: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_context(viewport={"width": 1500, "height": 1000}).new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_selector("text=Datos ambientales que se pueden comparar", timeout=60_000)
        page.locator('input[autocomplete="username"]').fill("admin")
        page.locator('input[type="password"]').first.fill("Interop#2026")
        page.get_by_role("button", name="Ingresar").click()
        page.wait_for_selector("text=Panorama de la infraestructura", timeout=120_000)

        page.get_by_role("link", name="Ingesta").click()
        page.wait_for_selector("text=Carga de archivos y control de calidad", timeout=90_000)
        page.wait_for_timeout(2500)

        page.locator('input[type="file"]').set_input_files(csv_path)
        page.wait_for_selector("text=Filas en el archivo", timeout=120_000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(out / "19-ingesta.png"))

        page.get_by_role("button", name="Validar y cargar").click()
        page.wait_for_selector("text=Lote procesado", timeout=180_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(out / "20-ingesta-resultado.png"))
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "shots", sys.argv[2] if len(sys.argv) > 2 else "/shots/carga_ui.csv")
