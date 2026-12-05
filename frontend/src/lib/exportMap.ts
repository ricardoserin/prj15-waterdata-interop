/** Mapa vectorial georreferenciado exportable; sin teselas de terceros ni claves API. */
import type { MapStation } from "../api/types";
import { escapeXml } from "./exportFigure";

export interface MapVector { svg: string; width: number; height: number }

const num = (n: number) => Number(n.toFixed(2));
const fixed = (n: number, digits = 2) => n.toFixed(digits);

export function createStationMapSvg(stations: MapStation[], rateColor: (rate: number | null) => string): MapVector {
  const width = 1100;
  const legendRows = Math.max(1, Math.ceil(stations.length / 3));
  const height = 790 + legendRows * 23;
  const margin = { left: 98, right: 75, top: 40, bottom: height - 40 - 465 };
  const pw = width - margin.left - margin.right;
  const ph = height - margin.top - margin.bottom;
  const coords = stations.filter((s) => Number.isFinite(s.latitude) && Number.isFinite(s.longitude));
  const lat = coords.map((s) => s.latitude);
  const lon = coords.map((s) => s.longitude);
  const b = coords.length
    ? { minLat: Math.min(...lat), maxLat: Math.max(...lat), minLon: Math.min(...lon), maxLon: Math.max(...lon) }
    : { minLat: -9, maxLat: -6, minLon: -80, maxLon: -77 };
  const latPad = Math.max((b.maxLat - b.minLat) * 0.14, 0.16);
  const lonPad = Math.max((b.maxLon - b.minLon) * 0.14, 0.16);
  const x0 = b.minLon - lonPad, x1 = b.maxLon + lonPad;
  const y0 = b.minLat - latPad, y1 = b.maxLat + latPad;
  const x = (p: number) => margin.left + ((p - x0) / (x1 - x0)) * pw;
  const y = (p: number) => margin.top + ((y1 - p) / (y1 - y0)) * ph;
  const parts: string[] = [
    `<rect width="${width}" height="${height}" fill="#fff"/>`,
    `<rect x="${margin.left}" y="${margin.top}" width="${pw}" height="${ph}" fill="#f3f7f7" stroke="#a8b8bf"/>`,
  ];
  for (let i = 0; i <= 5; i++) {
    const xx = margin.left + (i / 5) * pw;
    const yy = margin.top + (i / 5) * ph;
    const tickLon = x0 + ((x1 - x0) * i) / 5;
    const tickLat = y1 - ((y1 - y0) * i) / 5;
    parts.push(`<line x1="${num(xx)}" x2="${num(xx)}" y1="${margin.top}" y2="${margin.top + ph}" stroke="#d6e0e2" stroke-dasharray="4 6"/>`);
    parts.push(`<line x1="${margin.left}" x2="${margin.left + pw}" y1="${num(yy)}" y2="${num(yy)}" stroke="#d6e0e2" stroke-dasharray="4 6"/>`);
    parts.push(`<text x="${num(xx)}" y="${margin.top + ph + 23}" text-anchor="middle" font-family="sans-serif" fill="#4a5a63" font-size="14">${fixed(tickLon)}°</text>`);
    parts.push(`<text x="${margin.left - 13}" y="${num(yy + 4)}" text-anchor="end" font-family="sans-serif" fill="#4a5a63" font-size="14">${fixed(tickLat)}°</text>`);
  }
  parts.push(`<text x="${width / 2}" y="${margin.top + ph + 60}" text-anchor="middle" font-family="sans-serif" font-size="15" fill="#4a5a63">Longitud (WGS84)</text>`);
  parts.push(`<text transform="translate(30 ${height / 2}) rotate(-90)" text-anchor="middle" font-family="sans-serif" font-size="15" fill="#4a5a63">Latitud (WGS84)</text>`);
  const sorted = [...coords].sort((a, b) => a.code.localeCompare(b.code));
  for (const [index, s] of sorted.entries()) {
    const cx = x(s.longitude), cy = y(s.latitude);
    const radius = s.n ? 7 + Math.min(Math.sqrt(s.n) / 2, 12) : 6;
    const color = rateColor(s.exceedance_rate);
    parts.push(`<circle cx="${num(cx)}" cy="${num(cy)}" r="${num(radius)}" fill="${escapeXml(color)}" fill-opacity="${s.n ? 0.9 : 0.35}" stroke="#18262e" stroke-width="1.7" ${s.is_synthetic ? 'stroke-dasharray="4 3"' : ""}/>`);
    parts.push(`<text x="${num(cx)}" y="${num(cy + 4)}" font-family="sans-serif" font-size="12" font-weight="700" text-anchor="middle" fill="#fff">${index + 1}</text>`);
  }
  if (!sorted.length) {
    parts.push(`<text x="${width / 2}" y="${height / 2}" text-anchor="middle" font-family="sans-serif" fill="#4a5a63" font-size="20">Sin estaciones para los filtros seleccionados</text>`);
  }
  const baseY = margin.top + ph + 90;
  parts.push(`<text x="${margin.left}" y="${baseY}" font-family="sans-serif" font-size="16" font-weight="700" fill="#18262e">Estaciones (número indicado en el mapa)</text>`);
  sorted.forEach((s, i) => {
    const col = i % 3;
    const row = Math.floor(i / 3);
    const xx = margin.left + col * 325;
    const yy = baseY + 23 + row * 22;
    parts.push(`<text x="${xx}" y="${yy}" font-family="sans-serif" font-size="13" fill="#18262e">${i + 1}. ${escapeXml(s.name)} (${escapeXml(s.basin ?? "s/c")})</text>`);
  });
  const ly = height - 38;
  const cols: [number, string, string][] = [[110, "#2f7d62", "0 %"], [305, "#c9a227", "15 %"], [500, "#b4421f", "40 %+"]];
  for (const [xx, color, label] of cols) {
    parts.push(`<circle cx="${xx}" cy="${ly}" r="7" fill="${color}" stroke="#18262e"/>`);
    parts.push(`<text x="${xx + 14}" y="${ly + 5}" font-family="sans-serif" font-size="14" fill="#4a5a63">${label} fuera de ECA</text>`);
  }
  parts.push(`<text x="715" y="${ly + 5}" font-family="sans-serif" font-size="13" fill="#4a5a63">Tamaño = mediciones · borde punteado = sintético</text>`);
  parts.push(`<text x="${width / 2}" y="${ly - 40}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#4a5a63">Mapa esquemático georreferenciado; sin cartografía base ni interpolación. Puntos y coordenadas son los de la consulta.</text>`);
  return { svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">${parts.join("")}</svg>`, width, height };
}
