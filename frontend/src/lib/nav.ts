/** Navegación: solo se listan módulos implementados; cada entrada exige al menos uno de sus permisos. */
export interface NavItem {
  to: string;
  label: string;
  module: string;
  anyOf: string[];
}

export interface NavGroup {
  title: string;
  items: NavItem[];
}

export const NAV: NavGroup[] = [
  {
    title: "Análisis",
    items: [{ to: "/", label: "Panorama", module: "M10", anyOf: ["dashboard:scientific", "dashboard:operational", "dashboard:executive"] }],
  },
  {
    title: "Datos",
    items: [
      { to: "/fuentes", label: "Catálogo de fuentes", module: "M02", anyOf: ["sources:read"] },
      { to: "/observaciones", label: "Observaciones", module: "M04", anyOf: ["data:read"] },
    ],
  },
  {
    title: "Gobierno",
    items: [
      { to: "/usuarios", label: "Usuarios y roles", module: "M01", anyOf: ["users:read"] },
      { to: "/bitacora", label: "Bitácora", module: "M12", anyOf: ["audit:read"] },
    ],
  },
];

export function visibleNav(can: (...p: string[]) => boolean): NavGroup[] {
  return NAV.map((g) => ({ ...g, items: g.items.filter((i) => can(...i.anyOf)) })).filter((g) => g.items.length > 0);
}
