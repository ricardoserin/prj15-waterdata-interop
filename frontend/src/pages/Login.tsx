import { useMemo, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { ErrorNote } from "../components/ui";

const DEMO_USERS = ["admin", "investigador", "analista", "operador", "auditor", "directivo", "consulta"];
const SHOW_DEMO = import.meta.env.DEV || import.meta.env.VITE_SHOW_DEMO_USERS === "true";

/** Curvas de nivel generadas de forma determinista: el relieve de una cuenca andina estilizada. */
function Contours() {
  const paths = useMemo(() => {
    const out: string[] = [];
    for (let k = 0; k < 14; k++) {
      const r = 40 + k * 34;
      const pts: string[] = [];
      for (let i = 0; i <= 72; i++) {
        const a = (i / 72) * Math.PI * 2;
        const wob = 1 + 0.13 * Math.sin(3 * a + k * 0.5) + 0.07 * Math.sin(5 * a - k * 0.3) + 0.04 * Math.cos(9 * a + k);
        const x = 620 + Math.cos(a) * r * wob * 1.25;
        const y = 180 + Math.sin(a) * r * wob * 0.82;
        pts.push(`${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`);
      }
      out.push(pts.join(" ") + "Z");
    }
    return out;
  }, []);
  return (
    <svg className="contours" viewBox="0 0 800 700" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      {paths.map((d, i) => (
        <path key={d} d={d} fill="none" stroke={i % 5 === 4 ? "#5c7682" : "#33505c"} strokeWidth={i % 5 === 4 ? 1.4 : 0.8} />
      ))}
      <path d="M560,170 C520,260 470,300 430,380 S340,520 250,560 S110,640 -10,700" fill="none" stroke="#6fb3cf" strokeWidth="2.6" strokeLinecap="round" />
      <path d="M700,120 C650,190 610,220 575,260" fill="none" stroke="#6fb3cf" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

export function AuthArt() {
  return (
    <section className="auth__art" aria-label="Acerca del proyecto">
      <Contours />
      <div>
        <p className="auth__meta">Proyecto PRJ-15 · Gobernanza, interoperabilidad e IA explicable</p>
      </div>
      <div>
        <h1 className="auth__title">Interop Ambiental</h1>
        <p className="auth__question" style={{ marginTop: 16 }}>
          ¿Una arquitectura interoperable, con metadatos y control de calidad, mejora la integración y la reproducibilidad de los análisis
          ambientales frente a un flujo manual?
        </p>
      </div>
      <p className="auth__meta">Fuentes de referencia: SINIA, SENAMHI, ANA y GBIF.</p>
    </section>
  );
}

export function LoginPage() {
  const { status, login } = useAuth();
  const nav = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  if (status === "authenticated") return <Navigate to="/" replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
      const from = (location.state as { from?: string } | null)?.from ?? "/";
      nav(from, { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth">
      <AuthArt />
      <form className="auth__form" onSubmit={submit} noValidate>
        <h2>Iniciar sesión</h2>
        <ErrorNote error={error} />
        <label className="field">
          <span>Usuario o correo</span>
          <input name="username" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required autoFocus />
        </label>
        <label className="field">
          <span>Contraseña</span>
          <input name="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </label>
        <button className="btn btn--primary" type="submit" disabled={busy || !username || !password}>
          {busy ? "Verificando…" : "Iniciar sesión"}
        </button>
        <Link to="/recuperar" style={{ fontSize: "var(--fs-sm)" }}>
          ¿Olvidó su contraseña?
        </Link>
        {SHOW_DEMO && (
          <div className="demo-users">
            Cuentas de demostración, una por rol. La contraseña es la definida en <code>DEMO_PASSWORD</code>.
            <ul>
              {DEMO_USERS.map((u) => (
                <li key={u}>
                  <button type="button" className="btn btn--secondary btn--small" onClick={() => setUsername(u)}>
                    {u}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </form>
    </div>
  );
}
