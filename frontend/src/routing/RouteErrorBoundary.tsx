import { Component, type ErrorInfo, type ReactNode } from "react";
import { ErrorState } from "../components";
import { useI18n } from "../i18n";

interface RouteErrorBoundaryProps {
  children: ReactNode;
}

interface RouteErrorBoundaryState {
  hasError: boolean;
}

function LocalizedErrorFallback({ onReset }: { onReset: () => void }) {
  const { t } = useI18n();
  return (
    <main
      style={{
        maxWidth: "680px",
        margin: "var(--space-2xl) auto",
        padding: "0 var(--space-base)",
      }}
    >
      <ErrorState
        eyebrow={t("errorBoundary.eyebrow")}
        title={t("errorBoundary.title")}
        description={t("errorBoundary.desc")}
        onRetry={onReset}
        retryLabel={t("errorBoundary.retry")}
      />
    </main>
  );
}

export class RouteErrorBoundary extends Component<
  RouteErrorBoundaryProps,
  RouteErrorBoundaryState
> {
  state: RouteErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): RouteErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo) {
    // Intentionally omit raw exception stack traces from end-user UI surfaces.
  }

  render() {
    if (this.state.hasError) {
      return (
        <LocalizedErrorFallback
          onReset={() => {
            this.setState({ hasError: false });
            window.location.assign("/");
          }}
        />
      );
    }
    return this.props.children;
  }
}
