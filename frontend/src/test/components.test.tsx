import { render, screen, within } from "@testing-library/react";
import { Caption } from "../components/Figure";
import { DataTable } from "../components/DataTable";
import { SyntheticBand } from "../components/ui";
import type { Interpretation } from "../api/types";

const it_: Interpretation = {
  resumen: "Resumen de prueba.",
  hallazgos: ["Hallazgo A", "Hallazgo B"],
  significado: "Significado de prueba.",
  limitaciones: ["Incluye datos SINTÉTICOS generados para demostración.", "Otra limitación."],
};

describe("Caption (regla de interpretabilidad)", () => {
  it("muestra resumen, hallazgos, significado, limitaciones y fuente", () => {
    render(<Caption interpretation={it_} source="Fuente X" readingGuide={["Cada fila es un registro"]} />);
    const cap = screen.getByLabelText("Interpretación");
    for (const t of ["Resumen de prueba.", "Hallazgo A", "Hallazgo B", "Significado de prueba.", "Otra limitación.", "Fuente X", "Cada fila es un registro"]) {
      expect(within(cap).getByText(t)).toBeInTheDocument();
    }
  });

  it("resalta la limitación de datos sintéticos con el tramado", () => {
    render(<Caption interpretation={it_} />);
    expect(screen.getByText(/SINTÉTICOS/)).toHaveClass("caption__limit--synthetic");
  });

  it("muestra un marcador de carga mientras no hay interpretación", () => {
    render(<Caption interpretation={null} />);
    expect(screen.getByLabelText("Cargando interpretación")).toBeInTheDocument();
  });
});

describe("DataTable", () => {
  const rows = [
    { id: 1, name: "Arsénico", rate: 0.0406, n: 1158 },
    { id: 2, name: "Plomo", rate: 0.06, n: 1162 },
  ];
  const columns = [
    { key: "name", label: "Parámetro" },
    { key: "n", label: "Mediciones", kind: "integer" as const },
    { key: "rate", label: "Proporción", unit: "%", kind: "percent" as const },
  ];

  it("rotula encabezados con unidades, formatea números y añade interpretación al pie", () => {
    render(<DataTable label="Tabla 9" title="Prueba" columns={columns} rows={rows} rowKey={(r) => r.id} interpretation={it_} source="Fuente Y" />);
    expect(screen.getByRole("heading", { name: /Tabla 9\.\s*Prueba/ })).toBeInTheDocument();
    expect(screen.getByText("(%)")).toBeInTheDocument();
    expect(screen.getByText("1,158")).toBeInTheDocument();
    expect(screen.getByText("4.1 %")).toBeInTheDocument();
    expect(screen.getByText("Resumen de prueba.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Exportar" })).toBeInTheDocument();
  });

  it("muestra estado vacío con instrucción", () => {
    render(<DataTable label="Tabla 1" title="Vacía" columns={columns} rows={[] as typeof rows} rowKey={(r) => r.id} interpretation={it_} source="F" />);
    expect(screen.getByText(/No hay registros/)).toBeInTheDocument();
  });
});

describe("SyntheticBand", () => {
  it("no aparece sin datos sintéticos", () => {
    const { container } = render(<SyntheticBand share={0} />);
    expect(container).toBeEmptyDOMElement();
  });
  it("distingue datos totalmente sintéticos", () => {
    render(<SyntheticBand share={1} />);
    expect(screen.getByRole("note")).toHaveTextContent("Todos los datos mostrados son sintéticos");
  });
});
