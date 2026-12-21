import { AuthProvider, useAuth } from "./auth/AuthContext";
import { AppRoutes } from "./routing/AppRoutes";
import { RouteErrorBoundary } from "./routing/RouteErrorBoundary";

function SessionRoutes() {
  const { session } = useAuth();
  return <AppRoutes session={session} />;
}

export function App() {
  return (
    <RouteErrorBoundary>
      <AuthProvider>
        <SessionRoutes />
      </AuthProvider>
    </RouteErrorBoundary>
  );
}
