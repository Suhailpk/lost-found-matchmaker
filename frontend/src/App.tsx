import { useEffect, useState } from "react";
import { probeHealthSession, type SessionState } from "./auth/sessionContract";
import { AppRoutes } from "./routing/AppRoutes";
import { RouteErrorBoundary } from "./routing/RouteErrorBoundary";

export function App() {
  const [session, setSession] = useState<SessionState>({ status: "unknown" });

  useEffect(() => {
    const controller = new AbortController();
    void probeHealthSession(controller.signal).then((resolved) => {
      if (!controller.signal.aborted) {
        setSession(resolved);
      }
    });
    return () => controller.abort();
  }, []);

  return (
    <RouteErrorBoundary>
      <AppRoutes session={session} />
    </RouteErrorBoundary>
  );
}
