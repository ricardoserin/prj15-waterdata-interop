import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth/AuthContext";
import { Layout } from "./components/Layout";
import { Forbidden } from "./components/ui";
import { AuditPage } from "./pages/Audit";
import { DashboardPage } from "./pages/Dashboard";
import { LoginPage } from "./pages/Login";
import { ObservationsPage } from "./pages/Observations";
import { ChangePasswordForm, ConfirmResetPage, ProfilePage, RequestResetPage } from "./pages/Password";
import { SourcesPage } from "./pages/Sources";
import { UsersPage } from "./pages/Users";

function RequireAuth({ children }: { children: ReactNode }) {
  const { status, me } = useAuth();
  const location = useLocation();
  if (status === "loading") {
    return (
      <div className="empty" role="status" aria-live="polite">
        Abriendo sesión…
      </div>
    );
  }
  if (status === "anonymous") return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (me?.must_change_password && location.pathname !== "/perfil") {
    return (
      <div className="main" style={{ maxWidth: 640, margin: "0 auto" }}>
        <ChangePasswordForm forced />
      </div>
    );
  }
  return <>{children}</>;
}

function Guard({ anyOf, children }: { anyOf: string[]; children: ReactNode }) {
  const { can } = useAuth();
  return can(...anyOf) ? <>{children}</> : <Forbidden />;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/recuperar" element={<RequestResetPage />} />
      <Route path="/restablecer" element={<ConfirmResetPage />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route
          index
          element={
            <Guard anyOf={["dashboard:scientific", "dashboard:operational", "dashboard:executive"]}>
              <DashboardPage />
            </Guard>
          }
        />
        <Route path="fuentes" element={<Guard anyOf={["sources:read"]}><SourcesPage /></Guard>} />
        <Route path="observaciones" element={<Guard anyOf={["data:read"]}><ObservationsPage /></Guard>} />
        <Route path="usuarios" element={<Guard anyOf={["users:read"]}><UsersPage /></Guard>} />
        <Route path="bitacora" element={<Guard anyOf={["audit:read"]}><AuditPage /></Guard>} />
        <Route path="perfil" element={<ProfilePage />} />
        <Route path="*" element={<div className="panel"><h1>Página no encontrada</h1><p>La dirección no corresponde a ningún módulo.</p></div>} />
      </Route>
    </Routes>
  );
}
