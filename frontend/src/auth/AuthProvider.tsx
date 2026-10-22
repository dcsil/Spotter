import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import * as api from "../api/client";
import type { Supervisor } from "../api/types";

const TOKEN_KEY = "spotter.token";

interface AuthState {
  token: string | null;
  supervisor: Supervisor | null;
  /** True while a stored token is being checked with GET /v1/auth/me. */
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() =>
    sessionStorage.getItem(TOKEN_KEY),
  );
  const [supervisor, setSupervisor] = useState<Supervisor | null>(null);
  const [loading, setLoading] = useState(token !== null);

  const logout = useCallback(() => {
    sessionStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setSupervisor(null);
  }, []);

  useEffect(() => {
    api.setUnauthorizedHandler(logout);
  }, [logout]);

  useEffect(() => {
    if (!token) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    api
      .getMe(token)
      .then((me) => {
        if (!cancelled) setSupervisor(me);
      })
      .catch(() => {
        // a 401 already logged us out; other errors leave the login form visible
        if (!cancelled) logout();
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, logout]);

  const login = useCallback(async (email: string, password: string) => {
    const { access_token } = await api.login(email, password);
    sessionStorage.setItem(TOKEN_KEY, access_token);
    setLoading(true);
    setToken(access_token);
  }, []);

  const value = useMemo(
    () => ({ token, supervisor, loading, login, logout }),
    [token, supervisor, loading, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
