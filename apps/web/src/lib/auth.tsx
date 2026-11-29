import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, call, getToken, setToken, type Schemas } from "./api/client";

type User = Schemas["UserOut"];
type Ctx = { user: User | null; loading: boolean; signIn: (t: string, u: User) => void; signOut: () => void; refresh: () => Promise<void> };
const AuthCtx = createContext<Ctx>(null!);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const refresh = useCallback(async () => {
    if (!getToken()) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      setUser(await call(api.GET("/api/auth/me")));
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => void refresh(), [refresh]);
  const signIn = (t: string, u: User) => {
    setToken(t);
    setUser(u);
  };
  const signOut = () => {
    setToken(null);
    setUser(null);
  };
  return <AuthCtx.Provider value={{ user, loading, signIn, signOut, refresh }}>{children}</AuthCtx.Provider>;
}

export const useAuth = () => useContext(AuthCtx);
