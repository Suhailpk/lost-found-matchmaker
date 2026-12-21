import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { ApiError, AuthApi, type Registration, type VerifiedSession } from "./authApi";
import type { SessionState } from "./sessionContract";

export interface AuthContextValue {
  session: SessionState;
  refresh: () => Promise<void>;
  login: (identifier: string, password: string) => Promise<VerifiedSession>;
  register: (data: Registration) => Promise<void>;
  updateProfile: (firstName: string, lastName: string) => Promise<VerifiedSession>;
  changePassword: (current: string, password: string, confirm: string) => Promise<void>;
  requestReset: (email: string) => Promise<void>;
  confirmReset: (uid: string, token: string, password: string, confirm: string) => Promise<void>;
  logout: () => Promise<void>;
}
export const AuthContext = createContext<AuthContextValue | null>(null);
export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("Authentication provider is required.");
  return value;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<SessionState>({ status: "unknown" });
  const lastAuthenticated = useRef(false);
  const api = useRef(new AuthApi());
  const generation = useRef(0);
  const active = useRef<AbortController | null>(null);
  const mutation = useRef(false);
  const channel = useRef<BroadcastChannel | null>(null);
  const location = useLocation();
  const navigate = useNavigate();

  function publish(value: SessionState) {
    if (value.status === "authenticated") lastAuthenticated.current = true;
    if (value.status === "guest") lastAuthenticated.current = false;
    setSession(value);
  }

  function start() {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    const id = ++generation.current;
    return { controller, id };
  }

  async function refresh(blocking = true) {
    if (mutation.current) return;
    const wasAuthenticated = lastAuthenticated.current;
    const { controller, id } = start();
    // Hide stale private feature state while authority is being verified.
    if (wasAuthenticated && blocking) publish({ status: "unknown" });
    try {
      const identity = await api.current.me(controller.signal);
      if (generation.current === id && !controller.signal.aborted) publish(identity);
    } catch (error) {
      if (generation.current !== id || controller.signal.aborted) return;
      api.current.clear();
      if (error instanceof ApiError && error.status === 403) {
        publish(wasAuthenticated ? { status: "expired" } : { status: "guest", backendAvailable: true });
      } else {
        publish({ status: "unavailable", reason: "The account service is unavailable. Retry when it is reachable." });
      }
    }
  }

  async function run<T>(action: (signal: AbortSignal) => Promise<T>, onSuccess?: (value: T) => void): Promise<T> {
    if (mutation.current) throw new ApiError(0, "busy", "An account request is already in progress.");
    mutation.current = true;
    const { controller, id } = start();
    try {
      const result = await action(controller.signal);
      if (generation.current !== id || controller.signal.aborted) throw new ApiError(0, "cancelled", "Session changed. Please try again.");
      onSuccess?.(result);
      return result;
    } catch (error) {
      if (generation.current === id && error instanceof ApiError && error.status === 403) {
        mutation.current = false;
        await refresh();
      }
      throw error;
    } finally {
      if (generation.current === id) mutation.current = false;
    }
  }

  function announceChange() { channel.current?.postMessage("session-changed"); }
  function guest(signedOut = false) {
    api.current.clear();
    publish({ status: "guest", backendAvailable: true, signedOut });
    announceChange();
  }

  useEffect(() => {
    void refresh();
    function recheck() {
      if (document.visibilityState === "visible") void refresh(false);
    }
    window.addEventListener("focus", recheck);
    document.addEventListener("visibilitychange", recheck);
    if (typeof BroadcastChannel !== "undefined") {
      channel.current = new BroadcastChannel("matchmaker-session");
      channel.current.onmessage = () => {
        active.current?.abort();
        ++generation.current;
        mutation.current = false;
        api.current.clear();
        void refresh();
      };
    }
    return () => {
      active.current?.abort();
      ++generation.current;
      mutation.current = false;
      window.removeEventListener("focus", recheck);
      document.removeEventListener("visibilitychange", recheck);
      channel.current?.close();
      channel.current = null;
      api.current.clear();
    };
    // The provider's stable ref-backed operations always use the current session.
  }, []);

  const lastPath = useRef(location.pathname);
  useEffect(() => {
    if (lastPath.current === location.pathname) return;
    lastPath.current = location.pathname;
    void refresh();
  }, [location.pathname]);

  return (
    <AuthContext.Provider value={{
      session, refresh: () => refresh(),
      login: (identifier, password) => run(signal => api.current.login(identifier, password, signal), identity => {
        publish(identity); announceChange();
      }),
      register: data => run(signal => api.current.register(data, signal)),
      updateProfile: (first, last) => run(signal => api.current.profile(first, last, signal), publish),
      changePassword: (oldPassword, newPassword, confirm) => run(signal => api.current.changePassword(oldPassword, newPassword, confirm, signal), announceChange),
      requestReset: email => run(signal => api.current.reset(email, signal)),
      confirmReset: (uid, token, password, confirm) => run(signal => api.current.confirm(uid, token, password, confirm, signal), () => guest()),
      logout: () => run(signal => api.current.logout(signal), () => {
        guest(true); navigate("/", { replace: true });
      }),
    }}>
      {children}
    </AuthContext.Provider>
  );
}
