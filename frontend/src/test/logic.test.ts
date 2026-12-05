import { visibleNav } from "../lib/nav";
import { composeFigureSvg, escapeXml, slug, wrap } from "../lib/exportFigure";
import { eca, fmtNumber, fmtPct } from "../lib/format";
import { rateColor } from "../pages/Dashboard";
import { sourcesInterpretation } from "../pages/Sources";
import { api, setAccessToken } from "../api/client";
import type { Source } from "../api/types";

describe("navegación por permisos", () => {
  const canFrom = (perms: string[]) => (...p: string[]) => p.some((x) => perms.includes(x));
  it("un usuario de consulta no ve gobierno", () => {
    const titles = visibleNav(canFrom(["sources:read", "data:read", "dashboard:executive"])).map((g) => g.title);
    expect(titles).toEqual(["Análisis", "Datos"]);
  });
  it("el auditor ve la bitácora y usuarios", () => {
    const items = visibleNav(canFrom(["audit:read", "users:read"])).flatMap((g) => g.items.map((i) => i.to));
    expect(items).toEqual(["/usuarios", "/bitacora"]);
  });
});

describe("formato es-PE", () => {
  it("números, porcentajes y umbrales", () => {
    expect(fmtNumber(12591, 0)).toBe("12,591");
    expect(fmtNumber(0.05)).toBe("0.0500");
    expect(fmtPct(0.0806)).toBe("8.1 %");
    expect(eca(6.5, 8.5, "unidad de pH")).toBe("6.50–8.50 unidad de pH");
    expect(eca(null, 0.1, "mg/L")).toBe("≤ 0.1000 mg/L");
    expect(fmtNumber(null)).toBe("s/d");
  });
});

describe("exportación de figuras", () => {
  it("escapa XML y parte líneas", () => {
    expect(escapeXml(`<a & "b">`)).toBe("&lt;a &amp; &quot;b&quot;&gt;");
    expect(wrap("uno dos tres cuatro", 8)).toEqual(["uno dos", "tres", "cuatro"]);
    expect(slug("Proporción de excedencias")).toBe("Proporcion_de_excedencias");
  });
  it("compone un SVG con título, gráfico, interpretación y marca de sintético", () => {
    const { svg, height } = composeFigureSvg({
      label: "Figura 2",
      title: "Excedencias <ECA>",
      chartSvg: '<?xml version="1.0"?><svg width="700" height="300"><rect/></svg>',
      width: 700,
      height: 300,
      interpretation: { resumen: "R", hallazgos: ["H"], significado: "S", limitaciones: ["L"] },
      source: "Fuente",
      readingGuide: ["Lectura guiada"],
      synthetic: true,
    });
    expect(svg.startsWith("<svg xmlns")).toBe(true);
    expect(svg).toContain("Excedencias &lt;ECA&gt;");
    expect(svg).toMatch(/<svg x="0" y="\d+"/);
    expect(svg).not.toContain("<?xml");
    for (const t of ["DATOS SINTÉTICOS", "Cómo leer la figura", "Lectura guiada", "Hallazgos", "Qué significa", "Limitaciones", "Fuente: Fuente"]) expect(svg).toContain(t);
    expect(height).toBeGreaterThan(300);
  });
});

describe("escala de color de excedencias", () => {
  it("va de verde a rojo normativo y gris sin dato", () => {
    expect(rateColor(0)).toBe("rgb(47,125,98)");
    expect(rateColor(0.9)).toBe("rgb(180,66,31)");
    expect(rateColor(null)).toBe("#8a979d");
  });
});

describe("interpretación del catálogo", () => {
  const base = { license: null, verification_status: "pendiente", metadata_completeness: 0.5 } as unknown as Source;
  it("señala fuentes sin licencia y la ficha menos completa", () => {
    const it_ = sourcesInterpretation([
      { ...base, code: "A", metadata_completeness: 0.5 },
      { ...base, code: "B", license: "CC BY 4.0", verification_status: "verificada", metadata_completeness: 1 },
    ] as Source[])!;
    expect(it_.hallazgos.join(" ")).toContain("1 de 2 fuentes tienen el acceso verificado");
    expect(it_.hallazgos.join(" ")).toContain("La ficha menos completa es A");
    expect(it_.hallazgos.join(" ")).toContain("Sin licencia documentada: A.");
  });
});

describe("cliente HTTP", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    setAccessToken(null);
  });

  it("ante un 401 renueva el token una vez y reintenta", async () => {
    setAccessToken("viejo");
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const auth = (init?.headers as Record<string, string> | undefined)?.Authorization ?? "";
        calls.push(`${url} ${auth}`);
        if (url === "/api/auth/refresh") return new Response(JSON.stringify({ access_token: "nuevo" }), { status: 200 });
        if (auth === "Bearer viejo") return new Response(JSON.stringify({ detail: "expirado" }), { status: 401 });
        return new Response(JSON.stringify({ ok: true }), { status: 200 });
      }),
    );
    await expect(api.get("/api/sources")).resolves.toEqual({ ok: true });
    expect(calls).toEqual(["/api/sources Bearer viejo", "/api/auth/refresh ", "/api/sources Bearer nuevo"]);
  });

  it("propaga el detalle y el request id de los errores", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "Permiso requerido: users:read" }), { status: 403, headers: { "x-request-id": "abc" } })));
    await expect(api.get("/api/users")).rejects.toMatchObject({ status: 403, message: "Permiso requerido: users:read", requestId: "abc" });
  });
});
