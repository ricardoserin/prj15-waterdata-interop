# Captura del interruptor que reduce los avisos de datos sintéticos (en Administración).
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
        page.wait_for_timeout(3500)
        page.screenshot(path=str(out / "23-aviso-sintetico-activo.png"))

        page.get_by_role("link", name="Administración").click()
        page.wait_for_selector("text=Preferencias de interfaz", timeout=60_000)
        page.get_by_text("Reducir avisos de datos sintéticos").click()
        page.wait_for_timeout(3000)

        page.get_by_role("link", name="Panorama").click()
        page.wait_for_selector("text=Panorama de la infraestructura", timeout=60_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(out / "24-aviso-sintetico-reducido.png"))
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "shots")
