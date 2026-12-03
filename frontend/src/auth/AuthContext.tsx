import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useRef, type ReactNode } from "react";
import { api, ApiError, refreshSession, setSessionExpiredHandler } from "../api/client";
import type { Options, User } from "../api/types";
import { clearAllDrafts } from "../lib/offlineDrafts";

interface AuthState {
  user: User | null;
  loading: boolean;
  options: Options | undefined;
  setUser: (u: User) => void;
  logout: (reason?: string) => Promise<void>;
  can: (permission: string) => boolean;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api.get<User>("/api/auth/me");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          if (await refreshSession()) return api.get<User>("/api/auth/me");
          return null;
        }
        throw e;
      }
    },
    retry: false,
    staleTime: 60_000,
  });
  const user = me.data ?? null;

  const options = useQuery({
    queryKey: ["options"],
    queryFn: () => api.get<Options>("/api/options"),
    enabled: !!user && !user.must_change_password,
    staleTime: 5 * 60_000,
  });

  const logout = useCallback(
    async (reason?: string) => {
      try {
        await api.post("/api/auth/logout");
      } catch {
        /* already signed out */
      }
      await clearAllDrafts();
      if (reason) sessionStorage.setItem("hims_signout_reason", reason);
      // Mark signed out FIRST on the existing "me" query so every screen updates
      // (qc.clear() would detach the live query and the screen would never notice).
      await qc.cancelQueries();
      qc.setQueryData<User | null>(["me"], null);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
      qc.getMutationCache().clear();
    },
    [qc],
  );

  useEffect(() => {
    setSessionExpiredHandler(() => {
      qc.setQueryData(["me"], null);
      sessionStorage.setItem("hims_signout_reason", "Your session has ended. Please sign in again.");
    });
  }, [qc]);

  // Inactivity sign-out + keep the short-lived access token fresh while active.
  const lastActive = useRef(Date.now());
  const lastRefresh = useRef(Date.now());
  useEffect(() => {
    if (!user) return;
    const mark = () => (lastActive.current = Date.now());
    const events = ["mousedown", "keydown", "touchstart", "scroll"];
    events.forEach((e) => window.addEventListener(e, mark, { passive: true }));
    const idleMs = (options.data?.idle_timeout_minutes ?? 15) * 60_000;
    const timer = window.setInterval(async () => {
      const idle = Date.now() - lastActive.current;
      if (idle >= idleMs) {
        await logout("You were signed out after a period of inactivity.");
      } else if (idle < 5 * 60_000 && Date.now() - lastRefresh.current >= 5 * 60_000) {
        // Active recently: rotate tokens every 5 minutes so the session stays alive.
        lastRefresh.current = Date.now();
        await refreshSession();
      }
    }, 60_000);
    return () => {
      events.forEach((e) => window.removeEventListener(e, mark));
      window.clearInterval(timer);
    };
  }, [user, options.data?.idle_timeout_minutes, logout]);

  const value: AuthState = {
    user,
    loading: me.isLoading,
    options: options.data,
    setUser: (u) => qc.setQueryData<User | null>(["me"], u),
    logout,
    can: (p) => !!user?.permissions.includes(p),
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth must be used inside AuthProvider");
  return v;
}
