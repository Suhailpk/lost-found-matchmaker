import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  MatchingApiError,
  runMatchingSearch,
  type MatchingMode,
  type MatchingSearchResponse,
} from "../api/matchingApi";
import {
  OwnerApiError,
  getLostReport,
  listAllLostReports,
  listCategories,
  listLostLocations,
  listLostReportImages,
  type CategoryItem,
  type LostLocationOption,
  type LostReport,
  type LostReportImage,
} from "../api/ownerReportsApi";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  ErrorState,
  FieldError,
  Icon,
  ImagePreview,
  ImageUpload,
  Input,
  Select,
  Skeleton,
  StatusBadge,
  Textarea,
} from "../components";
import {
  localTodayIso,
  shortRef,
  checkImageDimensions,
} from "../features/owner/reportPresentation";
import {
  localizedDateRange,
  localizedReportStatusBadge,
  useI18n,
} from "../i18n";
import { SearchLoadingPanel } from "../features/search/SearchLoadingPanel";
import { SearchResultsSection } from "../features/search/SearchResultsSection";
import { useSearchSession } from "../features/search/SearchSessionContext";
import {
  SEARCH_EXAMPLES,
  formatCategoryDisplay,
  getSavedReportModeAvailability,
  parseInitialSearchRoute,
  unicodeCharCount,
  validateSearchInputs,
  type SearchWorkspaceTab,
} from "../features/search/searchUtils";
import styles from "../features/search/search.module.css";
import { isValidUuid } from "../auth/sessionContract";
import { IMAGE_QUERY_CONSTRAINTS, QUERY_COPY } from "../tokens/designTokens";

export function SearchWorkspacePage() {
  const { locale, t, tp, translateDynamicKey, formatNumber } = useI18n();
  const [searchParams, setSearchParams] = useSearchParams();
  const tabConfig = useMemo<
    readonly {
      id: SearchWorkspaceTab;
      title: string;
      description: string;
      icon: "notes" | "photo" | "layers" | "inbox";
    }[]
  >(
    () => [
      { id: "text", title: t("search.mode.text"), description: t("search.mode.textDesc"), icon: "notes" },
      { id: "image", title: t("search.mode.image"), description: t("search.mode.imageDesc"), icon: "photo" },
      { id: "combined", title: t("search.mode.combined"), description: t("search.mode.combinedDesc"), icon: "layers" },
      { id: "report", title: t("search.mode.report"), description: t("search.mode.reportDesc"), icon: "inbox" },
    ],
    [t],
  );

  const initialRoute = useMemo(() => parseInitialSearchRoute(searchParams), [searchParams]);

  const {
    activeTab,
    setActiveTab,
    reportMode,
    setReportMode,
    selectedReportId,
    setSelectedReportId,
    queryText,
    setQueryText,
    queryImage,
    setQueryImage,
    categoryId,
    setCategoryId,
    selectedLocationIds,
    setSelectedLocationIds,
    foundFrom,
    setFoundFrom,
    foundUntil,
    setFoundUntil,
    includeUnknownDates,
    setIncludeUnknownDates,
    expanded,
    setExpanded,
    searchResponse,
    querySnapshot,
    selectedCompareIds,
    unavailableItemIds,
    liveCatalogById,
    recordSearchSuccess,
    clearSearchResults,
    toggleCompareCandidate,
    setCompareSelection,
  } = useSearchSession();

  // Reference metadata
  const [metaLoading, setMetaLoading] = useState(true);
  const [metaError, setMetaError] = useState<string | null>(null);
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [locations, setLocations] = useState<LostLocationOption[]>([]);
  const [reports, setReports] = useState<LostReport[]>([]);

  // Validation & concurrency guards (transient UI status)
  const [photoValidationError, setPhotoValidationError] = useState<string | null>(null);
  const [externalReportError, setExternalReportError] = useState<string | null>(null);
  const [reportImages, setReportImages] = useState<LostReportImage[]>([]);
  const [reportImagesLoadedId, setReportImagesLoadedId] = useState<string | null>(null);
  const [reportImagesLoading, setReportImagesLoading] = useState(false);

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [searchError, setSearchError] = useState<MatchingApiError | null>(null);
  const [cancelNotice, setCancelNotice] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);

  const metaAbortRef = useRef<AbortController | null>(null);
  const reportImgAbortRef = useRef<AbortController | null>(null);
  const searchAbortRef = useRef<AbortController | null>(null);
  const tRef = useRef(t);
  tRef.current = t;
  const requestGenRef = useRef(0);
  const workingRef = useRef(false);

  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const filtersHeadingRef = useRef<HTMLHeadingElement | null>(null);

  const loadMetadata = useCallback(async () => {
    metaAbortRef.current?.abort();
    const controller = new AbortController();
    metaAbortRef.current = controller;

    setMetaLoading(true);
    setMetaError(null);
    setExternalReportError(null);

    try {
      const [catsRes, locsRes, rptsRes] = await Promise.all([
        listCategories(controller.signal),
        listLostLocations(controller.signal),
        listAllLostReports(controller.signal).catch(() => ({ items: [] as LostReport[], totalCount: 0, truncated: false })),
      ]);
      if (controller.signal.aborted) return;
      setCategories(catsRes);
      setLocations(locsRes);
      setReports(rptsRes.items);

      // If deep-linked with a report UUID not returned in owner's reports list, probe backend explicitly to produce safe 404.
      if (initialRoute.reportId && !rptsRes.items.some((r) => r.publicId === initialRoute.reportId)) {
        try {
          const single = await getLostReport(initialRoute.reportId, controller.signal);
          if (!controller.signal.aborted) {
            setReports((prev) => (prev.some((r) => r.publicId === single.publicId) ? prev : [single, ...prev]));
          }
        } catch (err) {
          if (!controller.signal.aborted && err instanceof OwnerApiError && err.status === 404) {
            setExternalReportError(tRef.current("search.externalReportMissing"));
          }
        }
      }
    } catch (err) {
      if (controller.signal.aborted) return;
      setMetaError(
        err instanceof OwnerApiError
          ? err.message
          : tRef.current("search.metaErr"),
      );
    } finally {
      if (!controller.signal.aborted) setMetaLoading(false);
    }
  }, [initialRoute.reportId]);

  useEffect(() => {
    void loadMetadata();
    return () => {
      metaAbortRef.current?.abort();
      reportImgAbortRef.current?.abort();
      searchAbortRef.current?.abort();
      requestGenRef.current += 1;
    };
  }, [loadMetadata]);

  // Sync explicit URL navigation param changes while preserving in-memory results when returning to the active view.
  useEffect(() => {
    const hasExplicitRoute = searchParams.has("mode") || searchParams.has("source") || searchParams.has("report");
    if (hasExplicitRoute) {
      setActiveTab(initialRoute.tab);
      if (initialRoute.tab === "report" && searchParams.has("mode")) {
        setReportMode(initialRoute.reportMode);
      }
      if (initialRoute.reportId) {
        setSelectedReportId(initialRoute.reportId);
      }
    }
  }, [initialRoute.tab, initialRoute.reportMode, initialRoute.reportId, searchParams, setActiveTab, setReportMode, setSelectedReportId]);

  const openReports = useMemo(
    () => reports.filter((r) => r.status === "open"),
    [reports],
  );

  const selectedReport = useMemo(
    () => reports.find((r) => r.publicId === selectedReportId) ?? null,
    [reports, selectedReportId],
  );

  // Load images when saved report changes
  useEffect(() => {
    reportImgAbortRef.current?.abort();
    setReportImages([]);
    setReportImagesLoadedId(null);
    if (activeTab !== "report" || !selectedReport || !isValidUuid(selectedReport.publicId)) {
      return;
    }
    const targetId = selectedReport.publicId;
    const controller = new AbortController();
    reportImgAbortRef.current = controller;
    setReportImagesLoading(true);
    listLostReportImages(targetId, controller.signal)
      .then((imgs) => {
        if (!controller.signal.aborted) {
          setReportImages(imgs);
          setReportImagesLoadedId(targetId);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setReportImages([]);
          setReportImagesLoadedId(targetId);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setReportImagesLoading(false);
      });
  }, [activeTab, selectedReport]);

  const eligibleLocationSet = useMemo(
    () => new Set(locations.map((l) => l.publicId)),
    [locations],
  );

  const reportAvailability = useMemo(
    () =>
      getSavedReportModeAvailability(
        selectedReport,
        reportImages,
        eligibleLocationSet,
        expanded,
        selectedLocationIds,
      ),
    [selectedReport, reportImages, eligibleLocationSet, expanded, selectedLocationIds],
  );

  // Auto-pick best valid matching mode once images for the chosen report have loaded
  useEffect(() => {
    if (
      activeTab !== "report" ||
      !selectedReport ||
      reportImagesLoading ||
      reportImagesLoadedId !== selectedReport.publicId
    ) {
      return;
    }
    if (reportMode === "combined" && !reportAvailability.canRunCombined) {
      if (reportAvailability.hasText) setReportMode("text");
      else if (reportAvailability.hasImage) setReportMode("image");
    } else if (reportMode === "image" && !reportAvailability.hasImage && reportAvailability.hasText) {
      setReportMode("text");
    } else if (reportMode === "text" && !reportAvailability.hasText && reportAvailability.hasImage) {
      setReportMode("image");
    }
  }, [
    activeTab,
    selectedReport,
    reportImagesLoading,
    reportImagesLoadedId,
    reportAvailability.hasText,
    reportAvailability.hasImage,
    reportAvailability.canRunCombined,
    reportMode,
  ]);

  function updateNonSensitiveRouteParams(
    nextTab: SearchWorkspaceTab,
    nextReportId = selectedReportId,
    nextReportMode: MatchingMode = reportMode,
  ) {
    const next = new URLSearchParams();
    if (nextTab === "report") {
      next.set("source", "report");
      next.set("mode", nextReportMode);
      if (nextReportId && isValidUuid(nextReportId)) {
        next.set("report", nextReportId);
      }
    } else {
      next.set("mode", nextTab);
    }
    setSearchParams(next, { replace: true });
  }

  function handleTabChange(nextTab: SearchWorkspaceTab) {
    setActiveTab(nextTab);
    setFieldErrors({});
    setSearchError(null);
    clearSearchResults();
    setCancelNotice(null);
    updateNonSensitiveRouteParams(nextTab);
  }

  function handleTabKeyDown(idx: number, event: KeyboardEvent<HTMLButtonElement>) {
    let targetIdx: number | null = null;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      targetIdx = (idx + 1) % tabConfig.length;
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      targetIdx = (idx - 1 + tabConfig.length) % tabConfig.length;
    } else if (event.key === "Home") {
      targetIdx = 0;
    } else if (event.key === "End") {
      targetIdx = tabConfig.length - 1;
    }
    if (targetIdx !== null) {
      event.preventDefault();
      handleTabChange(tabConfig[targetIdx].id);
      tabRefs.current[targetIdx]?.focus();
    }
  }

  function toggleLocationFilter(locId: string, checked: boolean) {
    setSelectedLocationIds((prev) =>
      checked ? (prev.includes(locId) ? prev : [...prev, locId]) : prev.filter((id) => id !== locId),
    );
    setFieldErrors((prev) => {
      if (!prev.locations) return prev;
      const copy = { ...prev };
      delete copy.locations;
      return copy;
    });
  }

  async function handleSelectQueryImage(file: File | null) {
    setPhotoValidationError(null);
    setFieldErrors((prev) => {
      if (!prev.query_image) return prev;
      const copy = { ...prev };
      delete copy.query_image;
      return copy;
    });
    if (!file) {
      setQueryImage(null);
      return;
    }
    const dimError = await checkImageDimensions(file, t);
    if (dimError) {
      setPhotoValidationError(dimError);
      setQueryImage(null);
      return;
    }
    setQueryImage(file);
  }

  function handleResetFilters() {
    setCategoryId("");
    setSelectedLocationIds([]);
    setFoundFrom("");
    setFoundUntil("");
    setIncludeUnknownDates(null);
    setExpanded(false);
    setFieldErrors({});
  }

  function handleClearQuery() {
    setQueryText("");
    setQueryImage(null);
    setPhotoValidationError(null);
    clearSearchResults();
    setSearchError(null);
    setCancelNotice(null);
    setFieldErrors({});
  }

  function handleCancelSearch() {
    requestGenRef.current += 1;
    searchAbortRef.current?.abort();
    searchAbortRef.current = null;
    workingRef.current = false;
    setSearching(false);
    setCancelNotice(t("search.cancelNotice"));
  }

  async function handleSubmitSearch(event?: FormEvent) {
    event?.preventDefault();
    if (workingRef.current) return;

    setCancelNotice(null);
    setSearchError(null);

    const todayIso = localTodayIso();
    const validation = validateSearchInputs(
      {
        tab: activeTab,
        queryText,
        queryImage,
        selectedLocationIds,
        foundFrom,
        foundUntil,
        selectedReport,
        selectedReportIdInput: selectedReportId,
        reportMode,
        reportImages,
        eligibleLocations: locations,
        expanded,
      },
      todayIso,
      t,
    );

    if (Object.keys(validation).length > 0) {
      setFieldErrors(validation);
      return;
    }

    setFieldErrors({});
    workingRef.current = true;
    setSearching(true);
    clearSearchResults();

    searchAbortRef.current?.abort();
    const controller = new AbortController();
    searchAbortRef.current = controller;
    const gen = ++requestGenRef.current;

    try {
      const commonFilters = {
        categoryId: categoryId || null,
        foundFrom: foundFrom || null,
        foundUntil: foundUntil || null,
        includeUnknownDates,
        expanded,
      };

      const res = await runMatchingSearch(
        activeTab === "report"
          ? {
              source: "report",
              mode: reportMode,
              lostReportId: selectedReport!.publicId,
              locationIds: expanded || selectedLocationIds.length > 0 ? selectedLocationIds : null,
              ...commonFilters,
            }
          : activeTab === "text"
            ? {
                source: "adhoc",
                mode: "text",
                queryText,
                locationIds: selectedLocationIds,
                ...commonFilters,
              }
            : activeTab === "image"
              ? {
                  source: "adhoc",
                  mode: "image",
                  queryImage: queryImage!,
                  locationIds: selectedLocationIds,
                  ...commonFilters,
                }
              : {
                  source: "adhoc",
                  mode: "combined",
                  queryText,
                  queryImage: queryImage!,
                  locationIds: selectedLocationIds,
                  ...commonFilters,
                },
        controller.signal,
      );

      if (controller.signal.aborted || requestGenRef.current !== gen) return;
      const snapshotLocationIds =
        activeTab === "report" && !expanded && selectedLocationIds.length === 0
          ? reportAvailability.stillEligibleLocations
          : selectedLocationIds;
      recordSearchSuccess(res, {
        source: activeTab === "report" ? "report" : "adhoc",
        mode: activeTab === "report" ? reportMode : activeTab,
        queryText: activeTab === "report" ? "" : queryText,
        queryImage: activeTab === "image" || activeTab === "combined" ? queryImage : null,
        report: activeTab === "report" ? selectedReport : null,
        reportPreviewUrl: activeTab === "report" && reportImages[0] ? reportImages[0].originalUrl : null,
        categoryId,
        locationIds: [...snapshotLocationIds],
        locationLabels: snapshotLocationIds
          .map((id) => locations.find((l) => l.publicId === id)?.label ?? "")
          .filter(Boolean),
      });
    } catch (err) {
      if (controller.signal.aborted || requestGenRef.current !== gen) return;
      if (err instanceof MatchingApiError) {
        setSearchError(err);
      } else {
        setSearchError(
          new MatchingApiError(0, "unexpected", t("search.unexpectedErr")),
        );
      }
    } finally {
      if (requestGenRef.current === gen) {
        workingRef.current = false;
        setSearching(false);
      }
    }
  }

  const effectiveUnknownChecked = includeUnknownDates ?? !(foundFrom || foundUntil);
  const currentChars = unicodeCharCount(queryText);
  const isOverTextLimit = currentChars > QUERY_COPY.maxTextChars;
  const activeModeForLoading: MatchingMode = activeTab === "report" ? reportMode : activeTab;

  const loadingScopeSummary =
    activeTab === "report" && selectedReport
      ? t("search.loadingScopeReport", { ref: shortRef("RPT", selectedReport.publicId) })
      : tp("search.loadingScopeLocations", "search.loadingScopeLocationsPlural", selectedLocationIds.length, {
          count: formatNumber(selectedLocationIds.length),
        });

  if (metaLoading) {
    return (
      <div className={styles.page} aria-label={t("search.loadingAria")}>
        <Skeleton variant="short-text" count={1} label={t("search.loadingHead")} />
        <Skeleton variant="card" count={2} label={t("search.loadingWorkspace")} />
      </div>
    );
  }

  if (metaError) {
    return (
      <ErrorState
        eyebrow={t("search.unavailableEyebrow")}
        title={t("search.unavailableTitle")}
        description={metaError}
        onRetry={() => void loadMetadata()}
      />
    );
  }

  return (
    <div className={styles.page}>
      <div className={styles.headerBlock}>
        <span className={styles.eyebrow}>{t("search.eyebrow")}</span>
        <h1 className="type-headline-lg">{t("search.title")}</h1>
        <p className={["type-body-md", styles.muted].join(" ")} style={{ maxWidth: "66ch" }}>
          {t("search.subtitle")}
        </p>
      </div>

      {/* 4-Destination Search Mode Tabs */}
      <div role="tablist" aria-label={t("search.modeLegend")} className={styles.modeGrid}>
        {tabConfig.map((tab, idx) => {
          const isSelected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              ref={(el) => {
                tabRefs.current[idx] = el;
              }}
              type="button"
              role="tab"
              id={`search-tab-${tab.id}`}
              aria-selected={isSelected}
              aria-controls={`search-panel-${tab.id}`}
              tabIndex={isSelected ? 0 : -1}
              onClick={() => handleTabChange(tab.id)}
              onKeyDown={(e) => handleTabKeyDown(idx, e)}
              className={[styles.modeTab, isSelected ? styles.modeTabActive : ""]
                .filter(Boolean)
                .join(" ")}
            >
              <span
                className={[styles.modeIcon, isSelected ? styles.modeIconActive : ""]
                  .filter(Boolean)
                  .join(" ")}
                aria-hidden="true"
              >
                <Icon name={tab.icon} size={20} />
              </span>
              <span className={styles.modeCopy}>
                <span
                  className="type-title-md"
                  style={isSelected ? { color: "var(--color-primary)" } : undefined}
                >
                  {tab.title}
                </span>
                <span className="type-body-sm muted">{tab.description}</span>
              </span>
            </button>
          );
        })}
      </div>

      {locations.length === 0 && (
        <Alert tone="warning" title={t("search.noLocsTitle")}>
          {t("search.noLocsBody")}
        </Alert>
      )}

      {cancelNotice && <Alert tone="info">{cancelNotice}</Alert>}

      {searchError && (
        <Alert
          tone={searchError.status === 429 || searchError.status === 503 ? "warning" : "error"}
          title={
            searchError.status === 429
              ? t("search.errTitle429")
              : searchError.status === 503
                ? t("search.errTitle503")
                : searchError.status === 404
                  ? t("search.errTitle404")
                  : t("search.errTitleGeneric")
          }
        >
          <p>{searchError.message}</p>
          {(searchError.status === 503 || searchError.status === 0) && (
            <div style={{ marginTop: "var(--space-sm)" }}>
              <Link to="/owner/reports/new" className={styles.textBtnLink}>
                {t("search.fileReportInstead")}
              </Link>
            </div>
          )}
        </Alert>
      )}

      {searching ? (
        <SearchLoadingPanel
          mode={activeModeForLoading}
          scopeSummary={loadingScopeSummary}
          onCancel={handleCancelSearch}
        />
      ) : (
        <form onSubmit={(e) => void handleSubmitSearch(e)} noValidate>
          <div className={styles.workspaceGrid}>
            {/* Left 8 Columns: Active Mode Panel */}
            <div className={styles.primaryPanel}>
              {activeTab === "text" && (
                <section
                  id="search-panel-text"
                  role="tabpanel"
                  aria-labelledby="search-tab-text"
                  className={styles.page}
                  style={{ gap: "var(--space-base)" }}
                >
                  <Textarea
                    id="search-query-textarea"
                    label={t("search.textLabel")}
                    required
                    value={queryText}
                    onChange={(e) => {
                      setQueryText(e.target.value);
                      if (fieldErrors.query_text) {
                        setFieldErrors((prev) => {
                          const c = { ...prev };
                          delete c.query_text;
                          return c;
                        });
                      }
                    }}
                    placeholder={t("search.textPlaceholder")}
                    hint={t("search.textHint", { max: formatNumber(QUERY_COPY.maxTextChars) })}
                    rows={4}
                    showCount
                    softMaxLength={QUERY_COPY.maxTextChars}
                    error={
                      fieldErrors.query_text ??
                      (isOverTextLimit
                        ? t("search.textMaxErr", { max: formatNumber(QUERY_COPY.maxTextChars) })
                        : undefined)
                    }
                  />

                  <div className={styles.inlineMeta}>
                    <button
                      type="button"
                      onClick={handleClearQuery}
                      className={styles.textBtnLink}
                    >
                      {t("search.clearTextResults")}
                    </button>
                  </div>

                  <div className={styles.chipsWrap}>
                    <span className="type-label-sm muted" style={{ textTransform: "uppercase" }}>
                      {t("search.examplesTitle")}
                    </span>
                    <div className={styles.chipsRow}>
                      {SEARCH_EXAMPLES.map((ex) => (
                        <button
                          key={ex.id}
                          type="button"
                          lang={ex.lang}
                          onClick={() => {
                            setQueryText(ex.query);
                            setFieldErrors((prev) => {
                              if (!prev.query_text) return prev;
                              const c = { ...prev };
                              delete c.query_text;
                              return c;
                            });
                          }}
                          className={styles.exampleChip}
                        >
                          {ex.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className={styles.panelFooter}>
                    <button
                      type="button"
                      onClick={() => handleTabChange("combined")}
                      className={styles.textBtnLink}
                    >
                      {t("search.addPhotoCombined")}
                    </button>
                    <Button
                      type="submit"
                      variant="primary"
                      size="lg"
                      disabled={searching || locations.length === 0}
                      leftIcon={<Icon name="search" size={18} />}
                    >
                      {t("search.submitSearch")}
                    </Button>
                  </div>
                </section>
              )}

              {activeTab === "image" && (
                <section
                  id="search-panel-image"
                  role="tabpanel"
                  aria-labelledby="search-tab-image"
                  className={styles.page}
                  style={{ gap: "var(--space-base)" }}
                >
                  <ImageUpload
                    label={t("search.photoLabel")}
                    value={queryImage}
                    onChange={(file) => void handleSelectQueryImage(file)}
                    onValidationError={(err) => setPhotoValidationError(err?.message ?? null)}
                    acceptedMimeTypes={IMAGE_QUERY_CONSTRAINTS.acceptedMimeTypes}
                    maxBytes={IMAGE_QUERY_CONSTRAINTS.maxBytes}
                    error={photoValidationError ?? fieldErrors.query_image}
                    hint={t("search.photoHint")}
                    privacyNotice={t("search.photoPrivacy")}
                  />

                  <div className={styles.panelFooter}>
                    <button
                      type="button"
                      onClick={handleClearQuery}
                      className={styles.textBtnLink}
                    >
                      {t("search.clearPhotoResults")}
                    </button>
                    <Button
                      type="submit"
                      variant="primary"
                      size="lg"
                      disabled={searching || locations.length === 0}
                      leftIcon={<Icon name="search" size={18} />}
                    >
                      {t("search.searchByPhoto")}
                    </Button>
                  </div>
                </section>
              )}

              {activeTab === "combined" && (
                <section
                  id="search-panel-combined"
                  role="tabpanel"
                  aria-labelledby="search-tab-combined"
                  className={styles.page}
                  style={{ gap: "var(--space-base)" }}
                >
                  <div className={styles.noticeBox}>
                    <Icon name="layers" size={18} />
                    <span className="type-body-sm">
                      {t("search.combinedNotice")}
                    </span>
                  </div>

                  <div className={styles.combinedGrid}>
                    <ImageUpload
                      label={t("search.combinedPhotoLabel")}
                      value={queryImage}
                      onChange={(file) => void handleSelectQueryImage(file)}
                      onValidationError={(err) => setPhotoValidationError(err?.message ?? null)}
                      acceptedMimeTypes={IMAGE_QUERY_CONSTRAINTS.acceptedMimeTypes}
                      maxBytes={IMAGE_QUERY_CONSTRAINTS.maxBytes}
                      error={photoValidationError ?? fieldErrors.query_image}
                      hint={t("search.combinedPhotoHint")}
                      privacyNotice={t("search.combinedPhotoPrivacy")}
                    />

                    <Textarea
                      label={t("search.combinedDescLabel")}
                      required
                      value={queryText}
                      onChange={(e) => {
                        setQueryText(e.target.value);
                        if (fieldErrors.query_text) {
                          setFieldErrors((prev) => {
                            const c = { ...prev };
                            delete c.query_text;
                            return c;
                          });
                        }
                      }}
                      placeholder={t("search.combinedDescPlaceholder")}
                      rows={5}
                      showCount
                      softMaxLength={QUERY_COPY.maxTextChars}
                      error={
                        fieldErrors.query_text ??
                        (isOverTextLimit
                          ? t("search.textMaxErr", { max: formatNumber(QUERY_COPY.maxTextChars) })
                          : undefined)
                      }
                    />
                  </div>

                  <div className={styles.panelFooter}>
                    <button
                      type="button"
                      onClick={handleClearQuery}
                      className={styles.textBtnLink}
                    >
                      {t("search.clearInputsResults")}
                    </button>
                    <Button
                      type="submit"
                      variant="primary"
                      size="lg"
                      disabled={searching || locations.length === 0}
                      leftIcon={<Icon name="search" size={18} />}
                    >
                      {t("search.runCombinedSearch")}
                    </Button>
                  </div>
                </section>
              )}

              {activeTab === "report" && (
                <section
                  id="search-panel-report"
                  role="tabpanel"
                  aria-labelledby="search-tab-report"
                  className={styles.page}
                  style={{ gap: "var(--space-base)" }}
                >
                  {externalReportError && (
                    <Alert tone="error" title={t("search.savedReportUnavailableTitle")}>
                      {externalReportError}
                    </Alert>
                  )}

                  {openReports.length === 0 ? (
                    <Alert
                      tone="info"
                      title={reports.length === 0 ? t("search.noSavedReportsTitle") : t("search.noOpenReportsTitle")}
                    >
                      <span>
                        {reports.length === 0
                          ? t("search.noSavedReportsBody")
                          : t("search.noOpenReportsBody")}
                      </span>
                      <Link
                        to={reports.length === 0 ? "/owner/reports/new" : "/owner/reports"}
                        className={styles.textBtnLink}
                      >
                        {reports.length === 0 ? t("search.results.noMatchTip4Title") : t("search.viewSavedReports")}
                      </Link>
                    </Alert>
                  ) : (
                    <Select
                      label={t("search.chooseReportLabel")}
                      required
                      value={openReports.some((r) => r.publicId === selectedReportId) ? selectedReportId : ""}
                      placeholder={t("search.chooseReportPlaceholder")}
                      onChange={(e) => {
                        const nextId = e.target.value;
                        setSelectedReportId(nextId);
                        setReportMode("combined");
                        setFieldErrors({});
                        setSearchError(null);
                        clearSearchResults();
                        setExpanded(false);
                        setSelectedLocationIds([]);
                        updateNonSensitiveRouteParams("report", nextId, "combined");
                      }}
                      error={fieldErrors.report}
                      options={openReports.map((rpt) => ({
                        value: rpt.publicId,
                        label: `${shortRef("RPT", rpt.publicId)} · ${formatCategoryDisplay(rpt.category, categories, locale)} (${t("search.openOptionSuffix")})`,
                      }))}
                    />
                  )}

                  {selectedReport && (
                    <div className={styles.reportPreviewCard}>
                      <div className={styles.inlineMeta}>
                        <div style={{ display: "flex", alignItems: "center", gap: "var(--space-sm)" }}>
                          <span className="type-mono-sm">{shortRef("RPT", selectedReport.publicId)}</span>
                          <StatusBadge
                            label={localizedReportStatusBadge(selectedReport.status, translateDynamicKey).label}
                            tone={localizedReportStatusBadge(selectedReport.status, translateDynamicKey).tone}
                          />
                        </div>
                        <Link to={`/owner/reports/${selectedReport.publicId}`} className={styles.textBtnLink}>
                          {t("search.inspectEditReport")}
                        </Link>
                      </div>

                      {selectedReport.status !== "open" && (
                        <Alert tone="warning" title={t("search.reportNotOpenTitle")}>
                          {t("search.reportNotOpenPrefix")}
                          <strong>{localizedReportStatusBadge(selectedReport.status, translateDynamicKey).label}</strong>.
                        </Alert>
                      )}

                      {selectedReport.descriptionEn && (
                        <p className={["type-body-md", styles.wrapText].join(" ")}>
                          {selectedReport.descriptionEn}
                        </p>
                      )}
                      {selectedReport.descriptionMl && (
                        <p lang="ml" className={["type-body-md", styles.wrapText].join(" ")}>
                          {selectedReport.descriptionMl}
                        </p>
                      )}

                      <p className="type-body-sm muted">
                        {t("search.reportDateSummary", {
                          range: localizedDateRange(selectedReport.lostFrom, selectedReport.lostUntil, locale, t),
                          count: formatNumber(reportAvailability.stillEligibleLocations.length),
                        })}
                      </p>

                      {reportAvailability.hasStaleLocation && (
                        <Alert tone="warning">
                          {t("search.staleLocationBase")}
                          {reportAvailability.stillEligibleLocations.length === 0
                            ? t("search.staleLocationZero")
                            : t("search.staleLocationSome")}
                        </Alert>
                      )}

                      {reportImagesLoading ? (
                        <Skeleton variant="short-text" count={1} label={t("search.checkingReportPhotos")} />
                      ) : reportImages.length > 0 ? (
                        <div style={{ maxWidth: "180px" }}>
                          <ImagePreview
                            src={reportImages[0].originalUrl}
                            alt={t("search.reportPhotoAlt")}
                            aspectRatio="4/3"
                          />
                        </div>
                      ) : (
                        <p className="type-body-sm muted">
                          {t("search.noReportPhoto")}
                        </p>
                      )}

                      <div className={styles.headerBlock}>
                        <span className="type-label-lg">{t("search.chooseReportMode")}</span>
                        <div className={styles.reportModeGrid}>
                          <label
                            className={[
                              styles.reportModeCard,
                              reportMode === "combined" ? styles.reportModeCardActive : "",
                              !reportAvailability.hasImage || !reportAvailability.hasText
                                ? styles.reportModeCardDisabled
                                : "",
                            ]
                              .filter(Boolean)
                              .join(" ")}
                          >
                            <input
                              type="radio"
                              name="saved-report-mode"
                              value="combined"
                              checked={reportMode === "combined"}
                              disabled={!reportAvailability.hasImage || !reportAvailability.hasText}
                              onChange={() => setReportMode("combined")}
                            />
                            <span className={styles.modeCopy}>
                              <span className="type-label-lg">{t("search.reportMode.combined")}</span>
                              <span className="type-body-sm muted">{t("search.reportMode.combinedDesc")}</span>
                            </span>
                          </label>

                          <label
                            className={[
                              styles.reportModeCard,
                              reportMode === "image" ? styles.reportModeCardActive : "",
                              !reportAvailability.hasImage ? styles.reportModeCardDisabled : "",
                            ]
                              .filter(Boolean)
                              .join(" ")}
                          >
                            <input
                              type="radio"
                              name="saved-report-mode"
                              value="image"
                              checked={reportMode === "image"}
                              disabled={!reportAvailability.hasImage}
                              onChange={() => setReportMode("image")}
                            />
                            <span className={styles.modeCopy}>
                              <span className="type-label-lg">{t("search.reportMode.image")}</span>
                              <span className="type-body-sm muted">{t("search.reportMode.imageDesc")}</span>
                            </span>
                          </label>

                          <label
                            className={[
                              styles.reportModeCard,
                              reportMode === "text" ? styles.reportModeCardActive : "",
                              !reportAvailability.hasText ? styles.reportModeCardDisabled : "",
                            ]
                              .filter(Boolean)
                              .join(" ")}
                          >
                            <input
                              type="radio"
                              name="saved-report-mode"
                              value="text"
                              checked={reportMode === "text"}
                              disabled={!reportAvailability.hasText}
                              onChange={() => setReportMode("text")}
                            />
                            <span className={styles.modeCopy}>
                              <span className="type-label-lg">{t("search.reportMode.text")}</span>
                              <span className="type-body-sm muted">{t("search.reportMode.textDesc")}</span>
                            </span>
                          </label>
                        </div>
                        <FieldError message={fieldErrors.report_mode} />
                      </div>
                    </div>
                  )}

                  <div className={styles.panelFooter}>
                    <Link to="/owner/reports" className={styles.textBtnLink}>
                      {t("search.manageReports")}
                    </Link>
                    <Button
                      type="submit"
                      variant="primary"
                      size="lg"
                      disabled={
                        searching ||
                        !selectedReport ||
                        selectedReport.status !== "open"
                      }
                      leftIcon={<Icon name="search" size={18} />}
                    >
                      {t("search.searchFromReport")}
                    </Button>
                  </div>
                </section>
              )}
            </div>

            {/* Right 4 Columns: Supported Filters & Verification Notice */}
            <aside className={styles.sidebarColumn} aria-label={t("search.filtersAsideAria")}>
              <div className={styles.filterCard}>
                <div className={styles.filterHeader}>
                  <h2 ref={filtersHeadingRef} tabIndex={-1} className="type-title-md">
                    {t("search.filtersHeading")}
                  </h2>
                  <button
                    type="button"
                    onClick={handleResetFilters}
                    className={styles.textBtnLink}
                  >
                    {t("search.resetFilters")}
                  </button>
                </div>

                {activeTab === "report" && selectedReport && (
                  <Checkbox
                    label={t("search.widenReportLabel")}
                    description={t("search.widenReportDesc")}
                    checked={expanded}
                    onChange={(e) => {
                      setExpanded(e.target.checked);
                      if (!e.target.checked) {
                        setSelectedLocationIds([]);
                      }
                      setFieldErrors({});
                    }}
                  />
                )}

                <Select
                  label={t("search.categoryLabel")}
                  optionalText={t("auth.optionalText")}
                  value={categoryId}
                  onChange={(e) => setCategoryId(e.target.value)}
                  placeholder={t("search.categoryAll")}
                  options={categories.map((cat) => ({
                    value: cat.publicId,
                    label:
                      locale === "ml" && cat.nameMl
                        ? `${cat.nameMl} (${cat.nameEn})`
                        : cat.nameMl
                          ? `${cat.nameEn} (${cat.nameMl})`
                          : cat.nameEn,
                  }))}
                />

                <div className={styles.headerBlock} style={{ gap: "var(--space-xs)" }}>
                  <div className={styles.inlineMeta}>
                    <span className="type-label-lg">
                      {t("search.locationsLegend")}{" "}
                      {activeTab !== "report" || expanded
                        ? t("search.locationsLegendSuffixOpen")
                        : t("search.locationsLegendSuffixSaved")}
                    </span>
                    {locations.length > 0 && (activeTab !== "report" || expanded) && (
                      <button
                        type="button"
                        className={styles.textBtnLink}
                        onClick={() =>
                          setSelectedLocationIds(
                            selectedLocationIds.length === locations.length
                              ? []
                              : locations.map((l) => l.publicId),
                          )
                        }
                      >
                        {selectedLocationIds.length === locations.length ? t("search.clearAll") : t("search.selectAll")}
                      </button>
                    )}
                  </div>

                  {locations.length === 0 ? (
                    <p className="type-body-sm muted">{t("search.noActiveLocations")}</p>
                  ) : (
                    <div className={styles.locationBox}>
                      {locations.map((loc) => {
                        const isSavedLoc =
                          activeTab === "report" &&
                          !expanded &&
                          reportAvailability.stillEligibleLocations.includes(loc.publicId);
                        const isDisabled = activeTab === "report" && !expanded;
                        return (
                          <Checkbox
                            key={loc.publicId}
                            label={loc.label}
                            description={loc.organization}
                            checked={isDisabled ? isSavedLoc : selectedLocationIds.includes(loc.publicId)}
                            disabled={isDisabled}
                            onChange={(e) => toggleLocationFilter(loc.publicId, e.target.checked)}
                          />
                        );
                      })}
                    </div>
                  )}
                  <FieldError message={fieldErrors.locations} />
                </div>

                <div className={styles.dateGrid}>
                  <Input
                    type="date"
                    label={t("search.dateFrom")}
                    optionalText={t("auth.optionalText")}
                    value={foundFrom}
                    max={localTodayIso()}
                    onChange={(e) => setFoundFrom(e.target.value)}
                    error={fieldErrors.found_from}
                  />
                  <Input
                    type="date"
                    label={t("search.dateUntil")}
                    optionalText={t("auth.optionalText")}
                    value={foundUntil}
                    max={localTodayIso()}
                    onChange={(e) => setFoundUntil(e.target.value)}
                    error={fieldErrors.found_until}
                  />
                </div>
                <FieldError message={fieldErrors.dates} />

                <Checkbox
                  label={t("search.includeUnknownDates")}
                  description={t("search.includeUnknownDatesDesc")}
                  checked={effectiveUnknownChecked}
                  onChange={(e) => setIncludeUnknownDates(e.target.checked)}
                />
              </div>

              <Card variant="low">
                <div style={{ display: "flex", alignItems: "flex-start", gap: "var(--space-sm)" }}>
                  <Icon name="shield-check" size={18} style={{ color: "var(--color-primary)" }} />
                  <div className={styles.headerBlock} style={{ gap: "var(--space-xs)" }}>
                    <span className="type-label-lg">{t("search.humanVerifyTitle")}</span>
                    <p className="type-body-sm muted">{t("search.aiNoticeCopy")}</p>
                  </div>
                </div>
              </Card>
            </aside>
          </div>
        </form>
      )}

      {!searching && searchResponse && (
        <SearchResultsSection
          response={searchResponse}
          categories={categories}
          locations={locations}
          querySnapshot={querySnapshot}
          selectedCompareIds={selectedCompareIds}
          unavailableItemIds={unavailableItemIds}
          liveCatalogById={liveCatalogById}
          onToggleCompare={toggleCompareCandidate}
          onSelectAllCompare={() => setCompareSelection(searchResponse.results.map((r) => r.itemId))}
          onClearCompare={() => setCompareSelection([])}
          onClearResults={clearSearchResults}
          onRefineText={() => {
            if (activeTab === "report") handleTabChange("text");
            setTimeout(() => document.getElementById("search-query-textarea")?.focus(), 0);
          }}
          onTryPhoto={() => handleTabChange("image")}
          onFocusFilters={() => filtersHeadingRef.current?.focus()}
        />
      )}
    </div>
  );
}
