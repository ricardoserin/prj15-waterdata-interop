import { useMemo, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Interpretation, Page, Role, User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { DataTable, type Column } from "../components/DataTable";
import { Caption, ExportMenu } from "../components/Figure";
import { exportVisibleTable } from "../lib/tableExport";
import { Badge, Drawer, ErrorNote, Segmented } from "../components/ui";
import { fmtDateTime } from "../lib/format";

const SOURCE_NOTE = "Interop Ambiental, administración de usuarios y roles (M01)";

export function usersInterpretation(rows: User[]): Interpretation {
  const inactive = rows.filter((u) => !u.is_active).length;
  const locked = rows.filter((u) => u.locked_until && new Date(u.locked_until) > new Date()).length;
  const temp = rows.filter((u) => u.must_change_password).length;
  const never = rows.filter((u) => !u.last_login_at).length;
  const byRole = rows.reduce<Record<string, number>>((a, u) => ({ ...a, [u.role.name]: (a[u.role.name] ?? 0) + 1 }), {});
  return {
    resumen: `${rows.length} cuentas: ${Object.entries(byRole).map(([r, n]) => `${n} ${r.toLowerCase()}`).join(", ")}.`,
    hallazgos: [
      `${inactive} desactivadas, ${locked} bloqueadas por intentos fallidos y ${temp} con contraseña temporal pendiente de cambio.`,
      `${never} cuentas nunca iniciaron sesión.`,
    ],
    significado: "Las cuentas sin uso o con contraseña temporal son superficie de ataque; conviene revisarlas periódicamente.",
    limitaciones: ["El listado muestra el estado actual; el historial de cambios de cada cuenta está en la bitácora."],
  };
}

function UserForm({ user, roles, onDone }: { user: User | null; roles: Role[]; onDone: () => void }) {
  const qc = useQueryClient();
  const { me } = useAuth();
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState(user?.email ?? "");
  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [role, setRole] = useState(user?.role.code ?? "consulta");
  const [active, setActive] = useState(user?.is_active ?? true);
  const [password, setPassword] = useState("");
  const [tempPwd, setTempPwd] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const done = () => {
    qc.invalidateQueries({ queryKey: ["users"] });
    onDone();
  };
  const save = useMutation({
    mutationFn: () =>
      user
        ? api.patch(`/api/users/${user.id}`, { email, full_name: fullName, role, is_active: active })
        : api.post("/api/users", { username, email, full_name: fullName, role, password, must_change_password: true }),
    onSuccess: done,
  });
  const reset = useMutation({
    mutationFn: () => api.post(`/api/users/${user!.id}/reset-password`, { temporary_password: tempPwd }),
    onSuccess: () => {
      setTempPwd("");
      setNotice("Contraseña temporal asignada. La persona deberá cambiarla al iniciar sesión; sus sesiones abiertas se cerraron.");
    },
  });
  const unlock = useMutation({
    mutationFn: () => api.post(`/api/users/${user!.id}/unlock`),
    onSuccess: () => {
      setNotice("Cuenta desbloqueada.");
      qc.invalidateQueries({ queryKey: ["users"] });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const isSelf = user?.id === me?.id;
  return (
    <>
      <form onSubmit={submit}>
        <ErrorNote error={save.error} />
        <div className="form-grid">
          {!user && (
            <label className="field field--wide">
              <span>Usuario</span>
              <input value={username} onChange={(e) => setUsername(e.target.value.toLowerCase())} required minLength={3} pattern="[a-z0-9._\-]+" autoComplete="off" />
            </label>
          )}
          <label className="field field--wide">
            <span>Nombre completo</span>
            <input value={fullName} onChange={(e) => setFullName(e.target.value)} required minLength={3} />
          </label>
          <label className="field field--wide">
            <span>Correo</span>
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </label>
          <label className="field">
            <span>Rol</span>
            <select value={role} onChange={(e) => setRole(e.target.value)}>
              {roles.map((r) => (
                <option key={r.code} value={r.code}>
                  {r.name}
                </option>
              ))}
            </select>
          </label>
          {user ? (
            <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 8, marginTop: 22 }}>
              <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} disabled={isSelf} />
              <span>Cuenta activa</span>
            </label>
          ) : (
            <label className="field">
              <span>Contraseña inicial</span>
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="new-password" />
              <small>Temporal: se pedirá cambiarla en el primer acceso.</small>
            </label>
          )}
        </div>
        <div style={{ marginTop: 20 }}>
          <button type="submit" className="btn btn--primary" disabled={save.isPending}>
            {user ? "Guardar cambios" : "Crear usuario"}
          </button>
        </div>
      </form>
      {user && (
        <section style={{ marginTop: 32, borderTop: "1px solid var(--rule)", paddingTop: 20 }}>
          <h3 style={{ marginBottom: 12 }}>Credenciales</h3>
          {notice && <div className="alert alert--ok" role="status">{notice}</div>}
          <ErrorNote error={reset.error ?? unlock.error} />
          <div style={{ display: "flex", gap: 12, alignItems: "flex-end", flexWrap: "wrap" }}>
            <label className="field" style={{ flex: 1, minWidth: 200 }}>
              <span>Contraseña temporal</span>
              <input type="password" value={tempPwd} onChange={(e) => setTempPwd(e.target.value)} autoComplete="new-password" />
            </label>
            <button type="button" className="btn btn--secondary" disabled={!tempPwd || reset.isPending} onClick={() => reset.mutate()}>
              Asignar contraseña temporal
            </button>
          </div>
          {user.locked_until && new Date(user.locked_until) > new Date() && (
            <button type="button" className="btn btn--secondary" style={{ marginTop: 12 }} onClick={() => unlock.mutate()}>
              Desbloquear cuenta
            </button>
          )}
        </section>
      )}
    </>
  );
}

function RolesMatrix({ roles, editable }: { roles: Role[]; editable: boolean }) {
  const qc = useQueryClient();
  const all = useMemo(() => {
    const m = new Map<string, Role["permissions"][number]>();
    roles.forEach((r) => r.permissions.forEach((p) => m.set(p.code, p)));
    return [...m.values()].sort((a, b) => a.module.localeCompare(b.module) || a.code.localeCompare(b.code));
  }, [roles]);
  const toggle = useMutation({
    mutationFn: ({ role, code, on }: { role: Role; code: string; on: boolean }) => {
      const set = new Set(role.permissions.map((p) => p.code));
      if (on) set.add(code);
      else set.delete(code);
      return api.put<Role>(`/api/roles/${role.code}/permissions`, { permissions: [...set] });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["roles"] }),
  });
  const readingGuide = [
    "Cada fila representa un permiso y cada columna de rol representa un perfil de usuario.",
    "Una casilla marcada significa permiso concedido; una casilla vacía significa acceso no concedido.",
    "La exportación conserva el estado de las casillas en el momento de la descarga (Sí/No).",
  ];
  const interpretation: Interpretation = {
    resumen: `La matriz compara ${all.length} permisos distintos entre ${roles.length} roles. Cada permiso se nombra recurso:acción y pertenece a un módulo.`,
    hallazgos: roles.map((r) => `${r.name}: ${r.permissions.length} permisos.`),
    significado: "La matriz define qué puede ver y hacer cada perfil; los cambios aplican de inmediato a las sesiones abiertas y quedan en la bitácora.",
    limitaciones: ["Los permisos de módulos de hitos posteriores (calidad, EDA, IA, reportes, alertas) ya existen, pero sus pantallas aún no están disponibles."],
  };
  return (
    <figure className="figure" style={{ marginTop: 0 }} aria-label="Tabla 2. Matriz de permisos por rol">
      <div className="figure__head">
        <h2 className="figure__title">
          <span className="figure__number">Tabla 2.</span>Matriz de permisos por rol
        </h2>
        <div className="figure__controls">
          <ExportMenu actions={[{
            label: "Excel (.xlsx) con interpretación",
            run: () => exportVisibleTable({
              label: "Tabla 2", title: "Matriz de permisos por rol", source: SOURCE_NOTE,
              interpretation, readingGuide,
              columns: [
                { key: "permission", label: "Permiso" },
                { key: "code", label: "Código" },
                { key: "module", label: "Módulo" },
                ...roles.map((role) => ({ key: `role_${role.code}`, label: role.name })),
              ],
              rows: all.map((permission) => ({
                permission: permission.description, code: permission.code, module: permission.module,
                ...Object.fromEntries(roles.map((role) => [`role_${role.code}`, role.permissions.some((p) => p.code === permission.code) ? "Sí" : "No"])),
              })),
            }),
          }]} />
        </div>
      </div>
      <div className="figure__body">
        <ErrorNote error={toggle.error} />
        <div className="table-wrap">
          <table className="data matrix">
            <thead>
              <tr>
                <th scope="col">Permiso</th>
                <th scope="col">Módulo</th>
                {roles.map((r) => (
                  <th key={r.code} scope="col" className="rot">
                    {r.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {all.map((p) => (
                <tr key={p.code}>
                  <td>
                    <div>{p.description}</div>
                    <div style={{ color: "var(--ink-3)", fontSize: "var(--fs-xs)" }}>{p.code}</div>
                  </td>
                  <td>{p.module}</td>
                  {roles.map((r) => {
                    const on = r.permissions.some((x) => x.code === p.code);
                    return (
                      <td key={r.code} className="c">
                        <input
                          type="checkbox"
                          checked={on}
                          disabled={!editable || toggle.isPending}
                          aria-label={`${r.name}: ${p.description}`}
                          onChange={(e) => toggle.mutate({ role: r, code: p.code, on: e.target.checked })}
                        />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <figcaption>
        <Caption interpretation={interpretation} source={SOURCE_NOTE} readingGuide={readingGuide} />
      </figcaption>
    </figure>
  );
}

export function UsersPage() {
  const { can } = useAuth();
  const [tab, setTab] = useState<"users" | "roles">("users");
  const [q, setQ] = useState("");
  const [editing, setEditing] = useState<User | "new" | null>(null);
  const users = useQuery({ queryKey: ["users", q], queryFn: () => api.get<Page<User>>("/api/users", { q, limit: 200 }) });
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api.get<Role[]>("/api/roles") });
  const rows = users.data?.items ?? [];
  const manage = can("users:manage");

  const columns: Column<User>[] = [
    { key: "username", label: "Usuario", render: (u) => (manage ? <button type="button" className="row-button" onClick={() => setEditing(u)}>{u.username}</button> : u.username) },
    { key: "full_name", label: "Nombre" },
    { key: "email", label: "Correo" },
    { key: "role", label: "Rol", value: (u) => u.role.name },
    {
      key: "state",
      label: "Estado",
      value: (u) => (!u.is_active ? "Desactivada" : u.locked_until && new Date(u.locked_until) > new Date() ? "Bloqueada" : u.must_change_password ? "Contraseña temporal" : "Activa"),
      render: (u) =>
        !u.is_active ? <Badge tone="neutral">Desactivada</Badge> : u.locked_until && new Date(u.locked_until) > new Date() ? <Badge tone="bad">Bloqueada</Badge> : u.must_change_password ? <Badge tone="warn">Contraseña temporal</Badge> : <Badge tone="ok">Activa</Badge>,
    },
    { key: "last_login_at", label: "Último acceso", kind: "datetime" },
  ];

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Usuarios y roles</h1>
          <p className="page-head__lede">Cuentas, perfiles y permisos. Cada cambio se registra en la bitácora.</p>
        </div>
        <div className="filters">
          <Segmented label="Vista" value={tab} onChange={setTab} options={[{ value: "users", label: "Usuarios" }, { value: "roles", label: "Roles y permisos" }]} />
          {tab === "users" && (
            <label className="field">
              <span>Buscar</span>
              <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Usuario, nombre o correo" />
            </label>
          )}
          {tab === "users" && manage && (
            <button type="button" className="btn btn--primary" onClick={() => setEditing("new")}>
              Crear usuario
            </button>
          )}
        </div>
      </div>
      <ErrorNote error={users.error ?? roles.error} />
      {tab === "users" ? (
        <DataTable label="Tabla 1" title="Cuentas de usuario" columns={columns} rows={rows} rowKey={(u) => u.id} interpretation={users.data ? usersInterpretation(rows) : null} source={SOURCE_NOTE} loading={users.isLoading} />
      ) : (
        roles.data && <RolesMatrix roles={roles.data} editable={can("roles:manage")} />
      )}
      {editing && roles.data && (
        <Drawer
          title={editing === "new" ? "Crear usuario" : editing.full_name}
          subtitle={editing === "new" ? undefined : `${editing.username} · creado ${fmtDateTime(editing.created_at)}`}
          onClose={() => setEditing(null)}
        >
          <UserForm user={editing === "new" ? null : editing} roles={roles.data} onDone={() => setEditing(null)} />
        </Drawer>
      )}
    </>
  );
}
