"""Pruebas de extremo a extremo (navegador real) del hito H1.

Requisitos: backend en :8000, frontend (vite preview o nginx) en E2E_BASE_URL (por defecto :4173),
Chrome/Chromium instalado. Uso:
    E2E_BASE_URL=http://localhost:8080 CHROME_PATH=/usr/bin/google-chrome python -m pytest e2e -q
"""

import io
import os
import uuid
import zipfile

import pytest
from playwright.sync_api import Page, expect, sync_playwright

BASE = os.environ.get("E2E_BASE_URL", "http://127.0.0.1:4173")
PASSWORD = os.environ.get("DEMO_PASSWORD", "Interop#2026")
CHROME = os.environ.get("CHROME_PATH", "/usr/bin/google-chrome")


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        kw = {"args": ["--no-sandbox", "--disable-gpu"]}
        if os.path.exists(CHROME):
            kw["executable_path"] = CHROME
        b = p.chromium.launch(**kw)
        yield b
        b.close()


def login(browser, username: str) -> Page:
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True, locale="es-PE", timezone_id="America/Lima")
    page = ctx.new_page()
    page.goto(f"{BASE}/login")
    page.get_by_label("Usuario o correo").fill(username)
    page.get_by_label("Contraseña").fill(PASSWORD)
    page.get_by_role("button", name="Iniciar sesión").click()
    expect(page.locator("main#contenido")).to_be_visible(timeout=15000)
    return page


def export(page: Page, figure_name: str, option: str):
    fig = page.get_by_role("figure", name=figure_name)
    fig.get_by_role("button", name="Exportar").click()
    with page.expect_download() as dl:
        fig.get_by_role("menuitem", name=option).click()
    d = dl.value
    path = d.path()
    with open(path, "rb") as fh:
        return d.suggested_filename, fh.read()


def test_dashboard_muestra_figuras_con_interpretacion(browser):
    page = login(browser, "analista")
    expect(page.get_by_role("heading", name="Panorama de cuencas")).to_be_visible()
    expect(page.get_by_role("note")).to_contain_text("sintéticos")
    for name in ("Tabla 1. Indicadores de la infraestructura", "Figura 2. Proporción de mediciones fuera de ECA por parámetro"):
        fig = page.get_by_role("figure", name=name)
        expect(fig.get_by_label("Interpretación")).to_contain_text("Significado")
    expect(page.locator(".leaflet-interactive").first).to_be_visible()
    page.context.close()


def test_exporta_figura_png_svg_y_excel(browser):
    page = login(browser, "investigador")
    name = "Figura 2. Proporción de mediciones fuera de ECA por parámetro"
    page.get_by_role("figure", name=name).locator("svg").first.wait_for()
    fn, png = export(page, name, "PNG de alta resolución (×3)")
    assert fn.endswith(".png") and png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 50_000
    fn, svg = export(page, name, "SVG vectorial")
    text = svg.decode("utf-8")
    assert fn.endswith(".svg") and "Limitaciones" in text and "DATOS SINTÉTICOS" in text
    fn, xlsx = export(page, name, "Excel con los datos de la figura")
    assert fn.endswith(".xlsx") and "xl/workbook.xml" in zipfile.ZipFile(io.BytesIO(xlsx)).namelist()
    page.context.close()


def test_operador_registra_fuente_y_queda_en_bitacora(browser):
    code = f"E2E_{uuid.uuid4().hex[:6].upper()}"
    page = login(browser, "operador")
    page.get_by_role("link", name="Catálogo de fuentes").click()
    page.get_by_role("button", name="Registrar fuente").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Código").fill(code)
    dialog.get_by_label("Nombre").fill("Fuente creada en prueba E2E")
    dialog.get_by_label("Institución").fill("Laboratorio de pruebas")
    dialog.get_by_role("button", name="Registrar fuente").click()
    expect(page.get_by_role("button", name=code)).to_be_visible()
    page.context.close()

    auditor = login(browser, "auditor")
    auditor.get_by_role("link", name="Bitácora").click()
    auditor.get_by_label("Operación").fill("source.create")
    expect(auditor.get_by_role("cell", name="operador").first).to_be_visible()
    auditor.get_by_role("button", name="Verificar integridad").click()
    expect(auditor.get_by_role("status")).to_contain_text("Cadena íntegra")
    auditor.context.close()


def test_consulta_no_ve_modulos_de_gobierno(browser):
    page = login(browser, "consulta")
    nav = page.get_by_role("navigation")
    expect(nav).to_contain_text("Catálogo de fuentes")
    expect(nav).not_to_contain_text("Bitácora")
    page.goto(f"{BASE}/bitacora")
    expect(page.get_by_role("heading", name="Sin acceso")).to_be_visible()
    expect(page.get_by_role("button", name="Registrar fuente")).to_have_count(0)
    page.context.close()


def test_cierre_de_sesion(browser):
    page = login(browser, "directivo")
    page.get_by_role("button", name="Cerrar sesión").click()
    expect(page.get_by_role("heading", name="Iniciar sesión")).to_be_visible()
    page.goto(f"{BASE}/")
    expect(page.get_by_role("heading", name="Iniciar sesión")).to_be_visible()
    page.context.close()
