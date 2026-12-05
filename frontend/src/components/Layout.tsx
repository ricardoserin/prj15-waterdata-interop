import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { visibleNav } from "../lib/nav";

export function BasinMark({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="6" fill="#24363f" />
      <path d="M6 22c4-1 5-6 9-6s5 4 11 2" fill="none" stroke="#6FB3CF" strokeWidth="2.4" strokeLinecap="round" />
      <path d="M8 12c3-2 6-3 9-1.5" fill="none" stroke="#d9734f" strokeWidth="2" strokeLinecap="round" strokeDasharray="2 2.5" />
    </svg>
  );
}

export function Layout() {
  const { me, can, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setOpen(false), [location.pathname]);
  const groups = visibleNav(can);

  return (
    <div className="shell">
      <div className="mobile-bar">
        <button type="button" onClick={() => setOpen(true)} aria-controls="sidebar" aria-expanded={open}>
          Menú
        </button>
        <span style={{ fontFamily: "var(--font-display)", fontWeight: 600 }}>Interop Ambiental</span>
      </div>
      <aside id="sidebar" className="sidebar" data-open={open} aria-label="Navegación principal">
        <Link to="/" className="brand">
          <BasinMark />
          <span className="brand__name">
            Interop Ambiental
            <span className="brand__sub">Proyecto PRJ-15</span>
          </span>
        </Link>
        <nav className="nav">
          {groups.map((g) => (
            <div key={g.title}>
              <p className="nav__group-title">{g.title}</p>
              {g.items.map((i) => (
                <NavLink key={i.to} to={i.to} end={i.to === "/"} className="nav__link">
                  {i.label}
                  <span className="nav__code">{i.module}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        {me && (
          <div className="sidebar__user">
            <strong>{me.full_name}</strong>
            <span>{me.role.name}</span>
            <div className="sidebar__actions">
              <Link to="/perfil">Mi cuenta</Link>
              <button type="button" onClick={() => void logout()}>
                Cerrar sesión
              </button>
            </div>
          </div>
        )}
      </aside>
      {open && <div className="drawer-backdrop" style={{ zIndex: 1050 }} onClick={() => setOpen(false)} aria-hidden="true" />}
      <main className="main" id="contenido">
        <Outlet />
      </main>
    </div>
  );
}
