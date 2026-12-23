import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  OwnerApiError,
  listCategories,
  listLostLocations,
  type CategoryItem,
  type LostLocationOption,
} from "../api/ownerReportsApi";
import { ErrorState, Icon, Skeleton } from "../components";
import { LostReportForm } from "../features/owner/LostReportForm";
import styles from "../features/owner/owner.module.css";
import { useI18n } from "../i18n";

export function OwnerReportNewPage() {
  const { t } = useI18n();
  const tRef = useRef(t);
  tRef.current = t;
  const navigate = useNavigate();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [locations, setLocations] = useState<LostLocationOption[]>([]);
  const abortRef = useRef<AbortController | null>(null);

  const loadFormOptions = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);

    try {
      const [cats, locs] = await Promise.all([
        listCategories(controller.signal),
        listLostLocations(controller.signal),
      ]);
      if (controller.signal.aborted) return;
      setCategories(cats);
      setLocations(locs);
    } catch (err) {
      if (controller.signal.aborted) return;
      setError(
        err instanceof OwnerApiError
          ? err.message
          : tRef.current("reports.new.unableOptions"),
      );
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadFormOptions();
    return () => {
      abortRef.current?.abort();
    };
  }, [loadFormOptions]);

  return (
    <div className={styles.pageCompact}>
      <div className={styles.topBarCopy}>
        <Link to="/owner/reports" className={styles.backLink}>
          <Icon name="chevron-left" size={18} />
          <span>{t("reports.new.back")}</span>
        </Link>
        <h1 className="type-headline-lg">{t("reports.new.title")}</h1>
        <p className="type-body-md muted">
          {t("reports.new.desc")}
        </p>
      </div>

      {loading ? (
        <Skeleton variant="card" count={2} label={t("reports.new.loadingOptions")} />
      ) : error ? (
        <ErrorState
          eyebrow={t("reports.new.setupUnavailable")}
          title={t("reports.new.setupFail")}
          description={error}
          onRetry={() => void loadFormOptions()}
        />
      ) : (
        <LostReportForm
          mode="create"
          categories={categories}
          locations={locations}
          cancelTo="/owner/reports"
          onSuccess={(report) => {
            navigate(`/owner/reports/${report.publicId}`, { replace: true });
          }}
        />
      )}
    </div>
  );
}
