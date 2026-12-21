import { Link } from "react-router-dom";
import { EmptyState } from "../components";

export function NotFoundPage() {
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
        }
      />
    </div>
  );
}
