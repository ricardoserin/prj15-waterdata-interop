# Captura del laboratorio cargando un experimento registrado (sin reentrenar).
from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://app:8501"


def main(out_dir: str) -> None:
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

        page.get_by_role("link", name="Laboratorio IA").click()
        page.wait_for_selector("text=Excedencia futura de DBO", timeout=90_000)
        page.wait_for_timeout(4000)

        page.get_by_role("tab", name="Experimentos registrados").click()
        page.wait_for_timeout(2500)
        page.get_by_label("Cargar un experimento").click()
        page.wait_for_timeout(800)
        page.get_by_role("option").nth(1).click()
        page.wait_for_timeout(800)
        page.get_by_role("button", name="Cargar resultados").click()
        page.wait_for_timeout(4000)
        page.get_by_role("tab", name="Resultados").click()
        page.wait_for_selector("text=Comparación de los cinco modelos", state="visible", timeout=90_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(out / "15-lab-registro.png"))
        page.mouse.move(760, 600)
        page.mouse.wheel(0, 700)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(out / "16-lab-tabla.png"))
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "shots")
