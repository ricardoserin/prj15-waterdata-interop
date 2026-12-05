import { createStationMapSvg } from "../lib/exportMap";
import { composeFigureSvg } from "../lib/exportFigure";
import { exportVisibleTable } from "../lib/tableExport";
import { api } from "../api/client";
import type { MapStation } from "../api/types";

const interpretation = {
  resumen: "Ejemplo de resumen",
  hallazgos: ["Se observa una proporción"],
  significado: "Interpretar con precaución",
  limitaciones: ["Datos de demostración"],
};

describe("Exportación completa de figuras", () => {
  it("compone un mapa SVG georreferenciado sin claves externas y conserva la interpretación", () => {
    const station = {
      code: "SYN-1", name: "Río Moche", basin: "Moche", latitude: -8.12, longitude: -78.98,
      n: 70, exceedance_rate: 0.12, is_synthetic: true,
    } as MapStation;
    const map = createStationMapSvg([station], () => "#2f7d62");
    expect(map.width).toBeGreaterThanOrEqual(1000);
    expect(map.svg).toContain("WGS84");
    expect(map.svg).toContain("Río Moche");
    expect(map.svg).toContain("stroke-dasharray");
    expect(map.svg).not.toContain("api_key");
    expect(map.svg).not.toContain("<image");
    const wrapped = composeFigureSvg({
      label: "Figura 1", title: "Estaciones", chartSvg: map.svg,
      width: map.width, height: map.height, interpretation,
      readingGuide: ["La posición corresponde a las coordenadas"], source: "Interop Ambiental", synthetic: true,
    });
    for (const item of ["Figura 1", "Cómo leer la figura", "La posición corresponde", "Interpretar con precaución", "Fuente: Interop Ambiental"]) {
      expect(wrapped.svg).toContain(item);
    }
    expect(wrapped.height).toBeGreaterThan(map.height);
  });

  it("genera un mapa legible sin estaciones", () => {
    expect(createStationMapSvg([], () => "#fff").svg).toContain("Sin estaciones");
  });
});

describe("Exportación XLSX de todas las tablas", () => {
  afterEach(() => vi.restoreAllMocks());
  it("envía valores numéricos y guía metodológica en el Excel", async () => {
    const spy = vi.spyOn(api, "download").mockResolvedValue(undefined);
    await exportVisibleTable({
      label: "Tabla 1", title: "Indicadores de prueba", source: "Sistema",
      columns: [{ key: "metric", label: "Indicador" }, { key: "rate", label: "Proporción", kind: "percent" }],
      rows: [{ metric: "Calidad", rate: 0.5 }], interpretation,
      readingGuide: ["Una proporción del 50 % equivale a la mitad"],
    });
    expect(spy).toHaveBeenCalledOnce();
    const [endpoint, name, options] = spy.mock.calls[0];
    expect(endpoint).toBe("/api/export/table.xlsx");
    expect(name).toMatch(/\.xlsx$/);
    const body = options?.body as Record<string, unknown>;
    expect(body.reading_guide).toEqual(["Una proporción del 50 % equivale a la mitad"]);
    expect(body.rows).toEqual([{ metric: "Calidad", rate: 0.5 }]);
    expect(body.interpretation).toEqual(interpretation);
  });
  it("no genera un Excel sin interpretación", () => {
    expect(() => exportVisibleTable({ label: "Tabla 1", title: "Sin cargar", source: "S", columns: [{ key: "a", label: "A" }], rows: [], interpretation: null })).toThrow("interpretación");
  });
});
