import { createContext, useContext, useEffect, useMemo, useState, ReactNode } from "react";
import { api, clearSession, getToken, setToken, setCsrf, getCsrf } from "./api";

type User = {
  id: string;
  email: string;
  display_name: string;
  global_role: string;
  is_active: boolean;
};

type AuthCtx = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
};

const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .get("/api/auth/me")
      .then((d) => setUser(d.user))
      .catch(() => {
        clearSession();
        setUser(null);
      })
      .finally(() => setLoading(false));
  }, []);

  const value = useMemo<AuthCtx>(
    () => ({
      user,
      loading,
      async login(email: string, password: string) {
        const d = await api.post("/api/auth/login", { email, password });
        setCsrf(d.csrf);
        setUser(d.user);
      },
      async logout() {
        try {
          await api.post("/api/auth/logout");
        } catch {
          /* ignore */
        }
        clearSession();
        setUser(null);
      },
    }),
    [user, loading]
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside provider");
  return v;
}
