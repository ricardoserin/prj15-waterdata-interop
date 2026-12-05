import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider } from "../auth/AuthContext";
import { App } from "../App";

function renderApp(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const ME = {
  id: "u1",
  username: "consulta",
  email: "consulta@example.org",
  full_name: "Usuario de consulta (demo)",
  role: { code: "consulta", name: "Usuario de consulta", dashboard: "executive" },
  permissions: ["sources:read", "data:read", "stations:read", "dashboard:executive"],
  must_change_password: false,
  last_login_at: null,
};

describe("flujo de autenticación", () => {
  afterEach(() => vi.restoreAllMocks());

  it("sin sesión redirige a login; credenciales inválidas muestran el error del servidor", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/auth/refresh") return new Response("{}", { status: 401 });
        if (url === "/api/auth/login") return new Response(JSON.stringify({ detail: "Credenciales inválidas o cuenta bloqueada temporalmente" }), { status: 401 });
        return new Response("{}", { status: 404 });
      }),
    );
    renderApp("/fuentes");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Usuario o correo"), "x");
    await user.type(screen.getByLabelText("Contraseña"), "y");
    await user.click(screen.getByRole("button", { name: "Iniciar sesión" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Credenciales inválidas");
  });

  it("un usuario de consulta no ve ni accede a Bitácora", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/auth/refresh") return new Response(JSON.stringify({ access_token: "t" }), { status: 200 });
        if (url === "/api/auth/me") return new Response(JSON.stringify(ME), { status: 200 });
        return new Response(JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }), { status: 200 });
      }),
    );
    renderApp("/bitacora");
    expect(await screen.findByRole("heading", { name: "Sin acceso" })).toBeInTheDocument();
    const nav = screen.getByRole("navigation");
    expect(nav).toHaveTextContent("Catálogo de fuentes");
    expect(nav).not.toHaveTextContent("Bitácora");
    expect(nav).not.toHaveTextContent("Usuarios y roles");
  });

  it("una contraseña temporal obliga a cambiarla antes de navegar", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/auth/refresh") return new Response(JSON.stringify({ access_token: "t" }), { status: 200 });
        if (url === "/api/auth/me") return new Response(JSON.stringify({ ...ME, must_change_password: true }), { status: 200 });
        return new Response("{}", { status: 200 });
      }),
    );
    renderApp("/fuentes");
    await waitFor(() => expect(screen.getByText(/Su contraseña es temporal/)).toBeInTheDocument());
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
  });
});
