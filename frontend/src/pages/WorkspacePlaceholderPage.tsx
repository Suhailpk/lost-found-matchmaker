import { Link, useParams } from "react-router-dom";
import { Card, StatusBadge } from "../components";

export interface WorkspacePlaceholderPageProps {
  title: string;
  phase: string;
  description: string;
}

export function WorkspacePlaceholderPage({
  title,
  phase,
  description,
}: WorkspacePlaceholderPageProps) {
  const params = useParams();

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-lg)" }}>
      <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-xs)" }}>
        <span className="type-mono-sm" style={{ color: "var(--color-tertiary)" }}>
          SCHEDULED FEATURE PLACEHOLDER • PHASE {phase}
        </span>
        <h1 className="type-headline-lg">{title}</h1>
        <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
          {description}
        </p>
      </div>

      <Card
        header={
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "var(--space-sm)" }}>
            <span className="type-title-md">Route Shell Ready</span>
            <StatusBadge label={`Pending Phase ${phase}`} tone="info" />
          </div>
        }
        footer={
          <Link to="/" className="type-label-lg">
            Return to landing page
          </Link>
        }
      >
        <p className="type-body-md">
          This responsive route is registered within the application shell and
          protected fail-closed routing guard. Live domain data and form
          mutations will be implemented in Phase {phase}.
        </p>
        {Object.keys(params).length > 0 && (
          <p className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
            Route parameters: {JSON.stringify(params)}
          </p>
        )}
      </Card>
    </div>
  );
}
