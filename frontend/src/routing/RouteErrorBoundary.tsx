import { Component, type ErrorInfo, type ReactNode } from "react";
import { ErrorState } from "../components";

interface RouteErrorBoundaryProps {
  children: ReactNode;
}

interface RouteErrorBoundaryState {
  hasError: boolean;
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
        <main
          style={{
            maxWidth: "680px",
            margin: "var(--space-2xl) auto",
            padding: "0 var(--space-base)",
          }}
        >
          <ErrorState
            eyebrow="Application Error"
            title="Something went wrong displaying this view"
            description="Reload the page or return to the public home screen."
            onRetry={() => {
              this.setState({ hasError: false });
              window.location.assign("/");
            }}
            retryLabel="Return to home page"
          />
        </main>
      );
    }
    return this.props.children;
  }
}
