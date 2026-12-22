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
  formatCategoryEnglish,
  formatDateRange,
  localTodayIso,
  reportStatusBadge,
  shortRef,
  checkImageDimensions,
} from "../features/owner/reportPresentation";
import { SearchLoadingPanel } from "../features/search/SearchLoadingPanel";
import { SearchResultsSection } from "../features/search/SearchResultsSection";
import { useSearchSession } from "../features/search/SearchSessionContext";
import {
  SEARCH_EXAMPLES,
  getSavedReportModeAvailability,
  parseInitialSearchRoute,
  unicodeCharCount,
  validateSearchInputs,
  type SearchWorkspaceTab,
} from "../features/search/searchUtils";
import styles from "../features/search/search.module.css";
import { isValidUuid } from "../auth/sessionContract";
import { IMAGE_QUERY_CONSTRAINTS, QUERY_COPY } from "../tokens/designTokens";

const TAB_CONFIG: readonly {
  id: SearchWorkspaceTab;
  title: string;
  description: string;
  icon: "notes" | "photo" | "layers" | "inbox";
}[] = [
  {
    id: "text",
    title: "Text search",
    description: "Describe color, material, or marks in English, Malayalam, or Manglish.",
    icon: "notes",
  },
  {
    id: "image",
    title: "Photo search",
    description: "Upload a transient JPEG or PNG reference photo of the item.",
    icon: "photo",
  },
  {
    id: "combined",
    title: "Combined search",
    description: "Pair a reference photograph with written details for closer matching.",
    icon: "layers",
  },
  {
    id: "report",
    title: "Saved lost report",
    description: "Match using an existing open lost-item report from your account.",
    icon: "inbox",
  },
];

export function SearchWorkspacePage() {
  const [searchParams, setSearchParams] = useSearchParams();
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
            setExternalReportError("The requested lost report could not be found or is unavailable under your account.");
          }
        }
      }
    } catch (err) {
      if (controller.signal.aborted) return;
      setMetaError(
        err instanceof OwnerApiError
          ? err.message
          : "Could not load search categories and participating locations.",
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
      targetIdx = (idx + 1) % TAB_CONFIG.length;
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      targetIdx = (idx - 1 + TAB_CONFIG.length) % TAB_CONFIG.length;
    } else if (event.key === "Home") {
      targetIdx = 0;
    } else if (event.key === "End") {
      targetIdx = TAB_CONFIG.length - 1;
    }
    if (targetIdx !== null) {
      event.preventDefault();
      handleTabChange(TAB_CONFIG[targetIdx].id);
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
    const dimError = await checkImageDimensions(file);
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
    setCancelNotice(
      "Search cancelled in this browser. If computation already started on the server, it finishes safely without storing your query.",
    );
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
          new MatchingApiError(0, "unexpected", "The search could not be completed. Please try again."),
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
      ? `Saved report ${shortRef("RPT", selectedReport.publicId)}`
      : `${selectedLocationIds.length} location${selectedLocationIds.length === 1 ? "" : "s"}`;

  if (metaLoading) {
    return (
      <div className={styles.page} aria-label="Loading search workspace">
        <Skeleton variant="short-text" count={1} label="Loading search heading" />
        <Skeleton variant="card" count={2} label="Loading search workspace" />
      </div>
    );
  }

  if (metaError) {
    return (
      <ErrorState
        eyebrow="Search Workspace Unavailable"
        title="Could not prepare archive search"
        description={metaError}
        onRetry={() => void loadMetadata()}
      />
    );
  }

  return (
    <div className={styles.page}>
      <div className={styles.headerBlock}>
        <span className={styles.eyebrow}>Archive Search · Controlled Local Pilot</span>
        <h1 className="type-headline-lg">Search recovered belongings</h1>
        <p className={["type-body-md", styles.muted].join(" ")} style={{ maxWidth: "66ch" }}>
          Search across eligible items held in custody using English, Malayalam, or Manglish descriptions, a transient reference photograph, both together, or one of your open lost reports.
        </p>
      </div>

      {/* 4-Destination Search Mode Tabs */}
      <div role="tablist" aria-label="Search modes" className={styles.modeGrid}>
        {TAB_CONFIG.map((tab, idx) => {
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
        <Alert tone="warning" title="No participating custody locations active">
          Ad hoc search requires at least one participating organization with an active custody location. Populate demo or participating organization locations before running live search.
        </Alert>
      )}

      {cancelNotice && <Alert tone="info">{cancelNotice}</Alert>}

      {searchError && (
        <Alert
          tone={searchError.status === 429 || searchError.status === 503 ? "warning" : "error"}
          title={
            searchError.status === 429
              ? "Search temporarily rate-limited or busy"
              : searchError.status === 503
                ? "AI matching service unavailable"
                : searchError.status === 404
                  ? "Lost report unavailable"
                  : "Search could not be completed"
          }
        >
          <p>{searchError.message}</p>
          {(searchError.status === 503 || searchError.status === 0) && (
            <div style={{ marginTop: "var(--space-sm)" }}>
              <Link to="/owner/reports/new" className={styles.textBtnLink}>
                File a lost-item report instead →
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
                    label="Describe what you lost"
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
                    placeholder="Color, material, brand, model markings, or distinctive features — supports English, Malayalam, and Manglish."
                    hint={`Maximum ${QUERY_COPY.maxTextChars} characters. Avoid sharing personal IDs or private verification codes.`}
                    rows={4}
                    showCount
                    softMaxLength={QUERY_COPY.maxTextChars}
                    error={
                      fieldErrors.query_text ??
                      (isOverTextLimit
                        ? `Description exceeds ${QUERY_COPY.maxTextChars} characters.`
                        : undefined)
                    }
                  />

                  <div className={styles.inlineMeta}>
                    <button
                      type="button"
                      onClick={handleClearQuery}
                      className={styles.textBtnLink}
                    >
                      Clear text &amp; results
                    </button>
                  </div>

                  <div className={styles.chipsWrap}>
                    <span className="type-label-sm muted" style={{ textTransform: "uppercase" }}>
                      Fill an example (English, Malayalam, Manglish — does not auto-search)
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
                      + Add a reference photo (Combined mode)
                    </button>
                    <Button
                      type="submit"
                      variant="primary"
                      size="lg"
                      disabled={searching || locations.length === 0}
                      leftIcon={<Icon name="search" size={18} />}
                    >
                      Search archive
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
                    label="Upload a transient reference photograph"
                    value={queryImage}
                    onChange={(file) => void handleSelectQueryImage(file)}
                    onValidationError={(err) => setPhotoValidationError(err?.message ?? null)}
                    acceptedMimeTypes={IMAGE_QUERY_CONSTRAINTS.acceptedMimeTypes}
                    maxBytes={IMAGE_QUERY_CONSTRAINTS.maxBytes}
                    error={photoValidationError ?? fieldErrors.query_image}
                    hint="Single-frame JPEG or PNG up to 8 MiB (max 6,000 px side, 12M pixels). Never stored permanently."
                    privacyNotice="Transient query photo — kept in memory only and removed after search."
                  />

                  <div className={styles.panelFooter}>
                    <button
                      type="button"
                      onClick={handleClearQuery}
                      className={styles.textBtnLink}
                    >
                      Clear photo &amp; results
                    </button>
                    <Button
                      type="submit"
                      variant="primary"
                      size="lg"
                      disabled={searching || locations.length === 0}
                      leftIcon={<Icon name="search" size={18} />}
                    >
                      Search by photo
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
                      Both your reference photograph and written description contribute to this hybrid search.
                    </span>
                  </div>

                  <div className={styles.combinedGrid}>
                    <ImageUpload
                      label="Reference photograph"
                      value={queryImage}
                      onChange={(file) => void handleSelectQueryImage(file)}
                      onValidationError={(err) => setPhotoValidationError(err?.message ?? null)}
                      acceptedMimeTypes={IMAGE_QUERY_CONSTRAINTS.acceptedMimeTypes}
                      maxBytes={IMAGE_QUERY_CONSTRAINTS.maxBytes}
                      error={photoValidationError ?? fieldErrors.query_image}
                      hint="JPEG or PNG up to 8 MiB (6,000 px / 12 MP max)."
                      privacyNotice="Transient query photo — never stored."
                    />

                    <Textarea
                      label="Description"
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
                      placeholder="Add details in English, Malayalam, or Manglish (e.g. strap wear, zip pocket, or marks)."
                      rows={5}
                      showCount
                      softMaxLength={QUERY_COPY.maxTextChars}
                      error={
                        fieldErrors.query_text ??
                        (isOverTextLimit
                          ? `Description exceeds ${QUERY_COPY.maxTextChars} characters.`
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
                      Clear inputs &amp; results
                    </button>
                    <Button
                      type="submit"
                      variant="primary"
                      size="lg"
                      disabled={searching || locations.length === 0}
                      leftIcon={<Icon name="search" size={18} />}
                    >
                      Run combined search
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
                    <Alert tone="error" title="Saved report unavailable">
                      {externalReportError}
                    </Alert>
                  )}

                  {openReports.length === 0 ? (
                    <Alert
                      tone="info"
                      title={reports.length === 0 ? "No saved lost reports found" : "No open lost reports available for search"}
                    >
                      <span>
                        {reports.length === 0
                          ? "You have no saved lost-item reports under your account yet. "
                          : "Only open lost-item reports can be used for matching search. Submit a draft or file a new report first. "}
                      </span>
                      <Link
                        to={reports.length === 0 ? "/owner/reports/new" : "/owner/reports"}
                        className={styles.textBtnLink}
                      >
                        {reports.length === 0 ? "File a lost-item report" : "View saved reports"}
                      </Link>
                    </Alert>
                  ) : (
                    <Select
                      label="Choose an authorized lost-item report"
                      required
                      value={openReports.some((r) => r.publicId === selectedReportId) ? selectedReportId : ""}
                      placeholder="Select a saved open report"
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
                        label: `${shortRef("RPT", rpt.publicId)} · ${formatCategoryEnglish(rpt.category, categories)} (open)`,
                      }))}
                    />
                  )}

                  {selectedReport && (
                    <div className={styles.reportPreviewCard}>
                      <div className={styles.inlineMeta}>
                        <div style={{ display: "flex", alignItems: "center", gap: "var(--space-sm)" }}>
                          <span className="type-mono-sm">{shortRef("RPT", selectedReport.publicId)}</span>
                          <StatusBadge
                            label={reportStatusBadge(selectedReport.status).label}
                            tone={reportStatusBadge(selectedReport.status).tone}
                          />
                        </div>
                        <Link to={`/owner/reports/${selectedReport.publicId}`} className={styles.textBtnLink}>
                          Inspect or edit report
                        </Link>
                      </div>

                      {selectedReport.status !== "open" && (
                        <Alert tone="warning" title="Report is not open for search">
                          Only <strong>open</strong> lost-item reports can be searched. This report is currently{" "}
                          <strong>{selectedReport.status}</strong>.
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
                        Date lost: {formatDateRange(selectedReport.lostFrom, selectedReport.lostUntil)} · Linked locations:{" "}
                        {reportAvailability.stillEligibleLocations.length} eligible
                      </p>

                      {reportAvailability.hasStaleLocation && (
                        <Alert tone="warning">
                          One or more locations saved on this report are no longer participating.
                          {reportAvailability.stillEligibleLocations.length === 0
                            ? " Enable explicit expansion in Search Filters and choose an active location to search."
                            : " Only currently eligible locations will be searched unless you enable explicit expansion."}
                        </Alert>
                      )}

                      {reportImagesLoading ? (
                        <Skeleton variant="short-text" count={1} label="Checking report photos" />
                      ) : reportImages.length > 0 ? (
                        <div style={{ maxWidth: "180px" }}>
                          <ImagePreview
                            src={reportImages[0].originalUrl}
                            alt="Primary authorized reference photo from saved report"
                            aspectRatio="4/3"
                          />
                        </div>
                      ) : (
                        <p className="type-body-sm muted">
                          No active private reference photo on this report (text-only saved-report matching available).
                        </p>
                      )}

                      <div className={styles.headerBlock}>
                        <span className="type-label-lg">Choose matching mode for this report</span>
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
                              <span className="type-label-lg">Combined</span>
                              <span className="type-body-sm muted">Uses saved photo + description.</span>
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
                              <span className="type-label-lg">Photo only</span>
                              <span className="type-body-sm muted">Uses saved reference image.</span>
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
                              <span className="type-label-lg">Text only</span>
                              <span className="type-body-sm muted">Uses saved description only.</span>
                            </span>
                          </label>
                        </div>
                        <FieldError message={fieldErrors.report_mode} />
                      </div>
                    </div>
                  )}

                  <div className={styles.panelFooter}>
                    <Link to="/owner/reports" className={styles.textBtnLink}>
                      Manage my reports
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
                      Search from saved report
                    </Button>
                  </div>
                </section>
              )}
            </div>

            {/* Right 4 Columns: Supported Filters & Verification Notice */}
            <aside className={styles.sidebarColumn} aria-label="Search filters and guidance">
              <div className={styles.filterCard}>
                <div className={styles.filterHeader}>
                  <h2 ref={filtersHeadingRef} tabIndex={-1} className="type-title-md">
                    Search filters
                  </h2>
                  <button
                    type="button"
                    onClick={handleResetFilters}
                    className={styles.textBtnLink}
                  >
                    Reset
                  </button>
                </div>

                {activeTab === "report" && selectedReport && (
                  <Checkbox
                    label="Widen search beyond saved report scope"
                    description="Enable explicit expansion to search additional active locations or broader found dates."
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
                  label="Category"
                  optionalText="Optional"
                  value={categoryId}
                  onChange={(e) => setCategoryId(e.target.value)}
                  placeholder="All supported categories"
                  options={categories.map((cat) => ({
                    value: cat.publicId,
                    label: cat.nameMl ? `${cat.nameEn} (${cat.nameMl})` : cat.nameEn,
                  }))}
                />

                <div className={styles.headerBlock} style={{ gap: "var(--space-xs)" }}>
                  <div className={styles.inlineMeta}>
                    <span className="type-label-lg">
                      Eligible custody locations{" "}
                      {activeTab !== "report" || expanded ? "*" : "(saved report default)"}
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
                        {selectedLocationIds.length === locations.length ? "Clear all" : "Select all"}
                      </button>
                    )}
                  </div>

                  {locations.length === 0 ? (
                    <p className="type-body-sm muted">No participating locations are active.</p>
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
                    label="Found from"
                    optionalText="Optional"
                    value={foundFrom}
                    max={localTodayIso()}
                    onChange={(e) => setFoundFrom(e.target.value)}
                    error={fieldErrors.found_from}
                  />
                  <Input
                    type="date"
                    label="Found until"
                    optionalText="Optional"
                    value={foundUntil}
                    max={localTodayIso()}
                    onChange={(e) => setFoundUntil(e.target.value)}
                    error={fieldErrors.found_until}
                  />
                </div>
                <FieldError message={fieldErrors.dates} />

                <Checkbox
                  label="Include items with unknown found dates"
                  description="Defaults to included when no date bounds are set, and excluded when a date range is entered."
                  checked={effectiveUnknownChecked}
                  onChange={(e) => setIncludeUnknownDates(e.target.checked)}
                />
              </div>

              <Card variant="low">
                <div style={{ display: "flex", alignItems: "flex-start", gap: "var(--space-sm)" }}>
                  <Icon name="shield-check" size={18} style={{ color: "var(--color-primary)" }} />
                  <div className={styles.headerBlock} style={{ gap: "var(--space-xs)" }}>
                    <span className="type-label-lg">Human verification required</span>
                    <p className="type-body-sm muted">{QUERY_COPY.aiNotice}</p>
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
