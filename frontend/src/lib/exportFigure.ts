/**
 * Exportación de figuras: compone un SVG autónomo con número, título, el gráfico, la interpretación
 * al pie y la fuente, y lo convierte a PNG de alta resolución (×3) cuando se pide.
 * Así el archivo exportado conserva la explicación aunque se separe de la aplicación.
 */
import type { Interpretation } from "../api/types";
import { saveBlob } from "../api/client";

const FONT = "Barlow, 'Segoe UI', Arial, sans-serif";

export function escapeXml(s: string): string {
  return s.replace(/[<>&'"]/g, (c) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;", "'": "&apos;", '"': "&quot;" })[c] as string);
}

export function wrap(text: string, maxChars: number): string[] {
  const words = text.split(/\s+/).filter(Boolean);
  const lines: string[] = [];
  let line = "";
  for (const w of words) {
    if ((line + " " + w).trim().length > maxChars && line) {
      lines.push(line);
      line = w;
    } else {
      line = (line + " " + w).trim();
    }
  }
  if (line) lines.push(line);
  return lines;
}

export interface FigureExportSpec {
  label: string;
  title: string;
  chartSvg: string;
  width: number;
  height: number;
  interpretation?: Interpretation | null;
  readingGuide?: string[];
  source: string;
  synthetic?: boolean;
}

export function composeFigureSvg(spec: FigureExportSpec): { svg: string; width: number; height: number } {
  const W = Math.max(spec.width, 640);
  const pad = 28;
  const chars = Math.max(34, Math.floor((W - 2 * pad) / 7));
  const parts: string[] = [];
  let y = 36;
  const titleLines = wrap(`${spec.label}. ${spec.title}`, Math.floor((W - 2 * pad) / 11));
  for (const l of titleLines) {
    parts.push(`<text x="${pad}" y="${y}" font-family="${FONT}" font-size="19" font-weight="600" fill="#18262e">${escapeXml(l)}</text>`);
    y += 26;
  }
  const chartY = y + 10;
  // Inserta el SVG del gráfico como elemento anidado: conserva las trazas vectoriales originales.
  const chart = spec.chartSvg.trim().replace(/^<\?xml[^>]*>\s*/, "").replace(/^<svg\b/, `<svg x="0" y="${chartY}"`);
  if (!chart.startsWith(`<svg x="0" y="${chartY}"`)) throw new Error("El gráfico no contiene un SVG válido");
  parts.push(chart);
  y = chartY + spec.height + 28;

  const line = (text: string, opts: { bold?: boolean; color?: string; indent?: number } = {}) => {
    for (const l of wrap(text, chars - (opts.indent ? 3 : 0))) {
      parts.push(
        `<text x="${pad + (opts.indent ?? 0)}" y="${y}" font-family="${FONT}" font-size="13.5" ${opts.bold ? 'font-weight="600"' : ""} fill="${opts.color ?? "#4a5a63"}">${escapeXml(l)}</text>`,
      );
      y += 20;
    }
  };
  parts.push(`<line x1="${pad}" x2="${W - pad}" y1="${y - 12}" y2="${y - 12}" stroke="#d5dbd6"/>`);
  y += 12;
  const it = spec.interpretation;
  if (spec.synthetic) line("DATOS SINTÉTICOS — no representan mediciones reales ni constituyen evidencia científica.", { bold: true, color: "#7a4e0b" });
  if (spec.readingGuide?.length) {
    line("Cómo leer la figura", { bold: true, color: "#18262e" });
    spec.readingGuide.forEach((guide) => line(`• ${guide}`, { indent: 10 }));
  }
  if (it) {
    line("Resumen", { bold: true, color: "#18262e" });
    line(it.resumen);
    if (it.hallazgos.length) {
      line("Hallazgos", { bold: true, color: "#18262e" });
      it.hallazgos.forEach((h) => line(`• ${h}`, { indent: 10 }));
    }
    line("Qué significa", { bold: true, color: "#18262e" });
    line(it.significado);
    if (it.limitaciones.length) {
      line("Limitaciones", { bold: true, color: "#18262e" });
      it.limitaciones.forEach((h) => line(`• ${h}`, { indent: 10 }));
    }
  } else {
    line("Interpretación no disponible para esta selección de datos.", { color: "#7a4e0b" });
  }
  line(`Fuente: ${spec.source}. Exportado: ${new Date().toISOString().slice(0, 16).replace("T", " ")} UTC.`, { color: "#6f7d84" });
  const H = y + 24;
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">` +
    `<rect width="100%" height="100%" fill="#ffffff"/>${parts.join("")}</svg>`;
  return { svg, width: W, height: H };
}

export function downloadSvg(svg: string, filename: string) {
  saveBlob(new Blob([svg], { type: "image/svg+xml;charset=utf-8" }), filename);
}

export async function svgToPng(svg: string, width: number, height: number, scale = 3): Promise<Blob> {
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml;charset=utf-8" }));
  try {
    const img = new Image();
    img.decoding = "async";
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error("No se pudo rasterizar la figura"));
      img.src = url;
    });
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Canvas no disponible");
    ctx.scale(scale, scale);
    ctx.drawImage(img, 0, 0, width, height);
    return await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("PNG vacío"))), "image/png"),
    );
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function slug(s: string): string {
  return s
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^A-Za-z0-9]+/g, "_")
    .replace(/^_|_$/g, "")
    .slice(0, 60);
}
