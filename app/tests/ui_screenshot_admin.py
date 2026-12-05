# Captura de alertas y administración.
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

        page.get_by_role("link", name="Alertas").click()
        page.wait_for_selector("text=Alertas operativas", timeout=90_000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(out / "21-alertas.png"))

        page.get_by_role("link", name="Administración").click()
        page.wait_for_selector("text=Parámetros y estado del sistema", timeout=90_000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(out / "22-administracion.png"))
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "shots")
