import { Link } from "react-router-dom";
import { EmptyState } from "../components";
import { useI18n } from "../i18n";

export interface NotFoundPageProps {
  signedIn?: boolean;
}

export function NotFoundPage({ signedIn = false }: NotFoundPageProps) {
  const { t } = useI18n();

  return (
    <div
      style={{
        maxWidth: "680px",
        margin: "0 auto",
        padding: "var(--space-2xl) var(--space-base)",
      }}
    >
      <EmptyState
        eyebrow={t("notFound.eyebrow")}
        title={t("notFound.title")}
        icon="search-off"
        description={t("notFound.desc")}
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
              {t("notFound.returnHome")}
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
              {signedIn ? t("notFound.openOwner") : t("notFound.signIn")}
            </Link>
          </div>
        }
      />
    </div>
  );
}
