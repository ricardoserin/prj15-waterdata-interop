import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { ErrorNote } from "../components/ui";
import { AuthArt } from "./Login";

const POLICY = "Mínimo 10 caracteres, con al menos una letra y un dígito.";

export function RequestResetPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.post("/api/auth/password-reset/request", { email: email.trim() });
      setSent(true);
    } catch (err) {
      setError(err);
    }
  };
  return (
    <div className="auth">
      <AuthArt />
      <form className="auth__form" onSubmit={submit}>
        <h2>Recuperar contraseña</h2>
        <ErrorNote error={error} />
        {sent ? (
          <div className="alert alert--ok" role="status">
            Si el correo corresponde a una cuenta activa, recibirá un enlace válido por 30 minutos.
          </div>
        ) : (
          <>
            <p>Escriba el correo de su cuenta. Le enviaremos un enlace de un solo uso.</p>
            <label className="field">
              <span>Correo</span>
              <input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
            </label>
            <button className="btn btn--primary" type="submit" disabled={!email}>
              Enviar enlace
            </button>
          </>
        )}
        <Link to="/login" style={{ fontSize: "var(--fs-sm)" }}>
          Volver a iniciar sesión
        </Link>
      </form>
    </div>
  );
}

export function ConfirmResetPage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [pwd, setPwd] = useState("");
  const [pwd2, setPwd2] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const mismatch = pwd2.length > 0 && pwd !== pwd2;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.post("/api/auth/password-reset/confirm", { token, new_password: pwd });
      setDone(true);
    } catch (err) {
      setError(err);
    }
  };
  return (
    <div className="auth">
      <AuthArt />
      <form className="auth__form" onSubmit={submit}>
        <h2>Nueva contraseña</h2>
        <ErrorNote error={error} />
        {!token && <div className="alert alert--error">El enlace no incluye un código. Solicite uno nuevo.</div>}
        {done ? (
          <div className="alert alert--ok" role="status">
            Contraseña actualizada. Se cerraron las sesiones abiertas en otros dispositivos.
          </div>
        ) : (
          <>
            <label className="field">
              <span>Nueva contraseña</span>
              <input type="password" autoComplete="new-password" value={pwd} onChange={(e) => setPwd(e.target.value)} required />
              <small>{POLICY}</small>
            </label>
            <label className={`field ${mismatch ? "field--error" : ""}`}>
              <span>Repita la contraseña</span>
              <input type="password" autoComplete="new-password" value={pwd2} onChange={(e) => setPwd2(e.target.value)} required />
              {mismatch && <small className="field__error">Las contraseñas no coinciden.</small>}
            </label>
            <button className="btn btn--primary" type="submit" disabled={!token || !pwd || mismatch}>
              Guardar contraseña
            </button>
          </>
        )}
        <Link to="/login" style={{ fontSize: "var(--fs-sm)" }}>
          Ir a iniciar sesión
        </Link>
      </form>
    </div>
  );
}

export function ChangePasswordForm({ forced = false }: { forced?: boolean }) {
  const { reload } = useAuth();
  const nav = useNavigate();
  const [current, setCurrent] = useState("");
  const [pwd, setPwd] = useState("");
  const [pwd2, setPwd2] = useState("");
  const [ok, setOk] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const mismatch = pwd2.length > 0 && pwd !== pwd2;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setOk(false);
    try {
      await api.post("/api/auth/change-password", { current_password: current, new_password: pwd });
      setOk(true);
      setCurrent("");
      setPwd("");
      setPwd2("");
      await reload();
      if (forced) nav("/", { replace: true });
    } catch (err) {
      setError(err);
    }
  };
  return (
    <form className="panel" onSubmit={submit} style={{ maxWidth: 520 }}>
      <h2 style={{ marginBottom: 12 }}>Cambiar contraseña</h2>
      {forced && <div className="alert alert--info">Su contraseña es temporal. Defina una nueva para continuar.</div>}
      <ErrorNote error={error} />
      {ok && (
        <div className="alert alert--ok" role="status">
          Contraseña cambiada. Se cerraron sus otras sesiones.
        </div>
      )}
      <div style={{ display: "grid", gap: 16 }}>
        <label className="field">
          <span>Contraseña actual</span>
          <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
        </label>
        <label className="field">
          <span>Nueva contraseña</span>
          <input type="password" autoComplete="new-password" value={pwd} onChange={(e) => setPwd(e.target.value)} required />
          <small>{POLICY}</small>
        </label>
        <label className={`field ${mismatch ? "field--error" : ""}`}>
          <span>Repita la nueva contraseña</span>
          <input type="password" autoComplete="new-password" value={pwd2} onChange={(e) => setPwd2(e.target.value)} required />
          {mismatch && <small className="field__error">Las contraseñas no coinciden.</small>}
        </label>
        <div>
          <button className="btn btn--primary" type="submit" disabled={!current || !pwd || mismatch}>
            Cambiar contraseña
          </button>
        </div>
      </div>
    </form>
  );
}

export function ProfilePage() {
  const { me } = useAuth();
  if (!me) return null;
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Mi cuenta</h1>
          <p className="page-head__lede">Datos de su sesión y permisos efectivos.</p>
        </div>
      </div>
      <div className="grid-2" style={{ marginTop: 0 }}>
        <ChangePasswordForm forced={me.must_change_password} />
        <section className="panel">
          <h2 style={{ marginBottom: 12 }}>Perfil</h2>
          <dl className="kv">
            <dt>Nombre</dt>
            <dd>{me.full_name}</dd>
            <dt>Usuario</dt>
            <dd>{me.username}</dd>
            <dt>Correo</dt>
            <dd>{me.email}</dd>
            <dt>Rol</dt>
            <dd>{me.role.name}</dd>
            <dt>Permisos</dt>
            <dd>{me.permissions.join(", ")}</dd>
          </dl>
        </section>
      </div>
    </>
  );
}
