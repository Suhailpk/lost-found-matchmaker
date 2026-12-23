import { AuthProvider, useAuth } from "./auth/AuthContext";
import { I18nProvider } from "./i18n";
import { AppRoutes } from "./routing/AppRoutes";
import { RouteErrorBoundary } from "./routing/RouteErrorBoundary";

function SessionRoutes() {
  const { session } = useAuth();
  return <AppRoutes session={session} />;
}

export function App() {
  return (
    <I18nProvider>
      <RouteErrorBoundary>
        <AuthProvider>
          <SessionRoutes />
        </AuthProvider>
      </RouteErrorBoundary>
    </I18nProvider>
  );
}
