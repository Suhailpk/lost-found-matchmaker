import { Link } from "react-router-dom";
import { EmptyState } from "../components";

export interface NotFoundPageProps {
  signedIn?: boolean;
}

export function NotFoundPage({ signedIn = false }: NotFoundPageProps) {
  return (
    <div
      style={{
        maxWidth: "680px",
        margin: "0 auto",
        padding: "var(--space-2xl) var(--space-base)",
      }}
    >
      <EmptyState
        eyebrow="404 • ROUTE NOT FOUND"
        title="We could not find that page"
        icon="search-off"
        description="The address you opened does not match a known Lost & Found Matchmaker route."
        actions={
          <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-sm)", justifyContent: "center" }}>
            <Link
              to="/"
              style={{
                display: "inline-flex",
                alignItems: "center",
                minHeight: "44px",
                padding: "var(--space-sm) var(--space-lg)",
                borderRadius: "var(--radius-sm)",
                backgroundColor: "var(--color-primary)",
                color: "var(--color-on-primary)",
                textDecoration: "none",
              }}
              className="type-label-lg"
            >
              Return to home page
            </Link>
            <Link
              to={signedIn ? "/owner" : "/sign-in"}
              style={{
                display: "inline-flex",
                alignItems: "center",
                minHeight: "44px",
                padding: "var(--space-sm) var(--space-base)",
                borderRadius: "var(--radius-sm)",
                border: "1px solid var(--color-outline)",
                color: "var(--color-on-surface)",
                textDecoration: "none",
              }}
              className="type-label-lg"
            >
              {signedIn ? "Open owner workspace" : "Sign in"}
            </Link>
          </div>
        }
      />
    </div>
  );
}
