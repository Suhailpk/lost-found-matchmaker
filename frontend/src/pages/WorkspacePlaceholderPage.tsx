import { Link, useParams, useSearchParams } from "react-router-dom";
import { isValidUuid } from "../auth/sessionContract";
import { Alert, Card, StatusBadge } from "../components";
import { shortRef } from "../features/owner/reportPresentation";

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
  const [searchParams] = useSearchParams();
  const selectedItemParam = searchParams.get("item");
  const validItemId = selectedItemParam && isValidUuid(selectedItemParam) ? selectedItemParam : null;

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

      {validItemId && (
        <Alert tone="info" title={`Possible match reference selected: ${shortRef("ITM", validItemId)}`}>
          <p className="type-body-sm">
            No ownership claim has been submitted yet. Evidence submission, claim tracking, and staff verification workflows are scheduled for Phase {phase}.
          </p>
          <p className="type-body-sm" style={{ marginTop: "var(--space-xs)" }}>
            <Link to={`/search/match/${validItemId}`}>Return to item comparison &amp; details</Link>
          </p>
        </Alert>
      )}

      <Card
        header={
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "var(--space-sm)" }}>
            <span className="type-title-md">Route Shell Ready</span>
            <StatusBadge label={`Pending Phase ${phase}`} tone="info" />
          </div>
        }
        footer={
          <Link to={validItemId ? `/search/match/${validItemId}` : "/"} className="type-label-lg">
            {validItemId ? "Back to item details" : "Return to landing page"}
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
