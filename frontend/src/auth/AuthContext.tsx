import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, refreshAccessToken, setAccessToken, setSessionLostHandler } from "../api/client";
import type { Me } from "../api/types";

type Status = "loading" | "anonymous" | "authenticated";

interface AuthValue {
  status: Status;
  me: Me | null;
  can: (...perms: string[]) => boolean;
  login: (username: string, password: string) => Promise<Me>;
  logout: () => Promise<void>;
  reload: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [me, setMe] = useState<Me | null>(null);
  const qc = useQueryClient();

  const clear = useCallback(() => {
    setAccessToken(null);
    setMe(null);
    setStatus("anonymous");
    qc.clear();
  }, [qc]);

  const reload = useCallback(async () => {
    const m = await api.get<Me>("/api/auth/me");
    setMe(m);
    setStatus("authenticated");
  }, []);

  useEffect(() => {
    setSessionLostHandler(clear);
    let cancelled = false;
    (async () => {
      const ok = await refreshAccessToken();
      if (cancelled) return;
      if (!ok) return setStatus("anonymous");
      try {
        await reload();
      } catch {
        if (!cancelled) clear();
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [clear, reload]);

  const login = useCallback(
    async (username: string, password: string) => {
      const tok = await api.post<{ access_token: string }>("/api/auth/login", { username, password });
      setAccessToken(tok.access_token);
      const m = await api.get<Me>("/api/auth/me");
      setMe(m);
      setStatus("authenticated");
      return m;
    },
    [],
  );

  const logout = useCallback(async () => {
    try {
      await api.post("/api/auth/logout");
    } finally {
      clear();
    }
  }, [clear]);

  const value = useMemo<AuthValue>(
    () => ({
      status,
      me,
      can: (...perms) => !!me && !me.must_change_password && perms.some((p) => me.permissions.includes(p)),
      login,
      logout,
      reload,
    }),
    [status, me, login, logout, reload],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth fuera de AuthProvider");
  return ctx;
}
