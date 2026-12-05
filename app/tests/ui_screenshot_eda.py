# Captura específica de las figuras del EDA (verificación visual).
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
        page.get_by_role("link", name="EDA").click()
        page.wait_for_selector("text=Exploración de los datos normalizados", timeout=90_000)
        page.wait_for_timeout(7000)
        page.mouse.move(760, 600)
        for i in range(1, 5):
            page.mouse.wheel(0, 950)
            page.wait_for_timeout(1200)
            page.screenshot(path=str(out / f"11-eda-scroll-{i}.png"))
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "shots")
