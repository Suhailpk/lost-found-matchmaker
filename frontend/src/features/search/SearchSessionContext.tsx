import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import type { CatalogItemDetail } from "../../api/catalogApi";
import type { MatchingMode, MatchingSearchResponse } from "../../api/matchingApi";
import type { LostReport } from "../../api/ownerReportsApi";
import type { SearchWorkspaceTab } from "./searchUtils";

export interface SearchQuerySnapshot {
  source: "adhoc" | "report";
  mode: MatchingMode;
  queryText: string;
  queryImage: File | null;
  report: LostReport | null;
  reportPreviewUrl: string | null;
  categoryId: string;
  locationIds: string[];
  locationLabels: string[];
}

export interface SearchSessionContextValue {
  activeTab: SearchWorkspaceTab;
  setActiveTab: (tab: SearchWorkspaceTab) => void;
  reportMode: MatchingMode;
  setReportMode: (mode: MatchingMode) => void;
  selectedReportId: string;
  setSelectedReportId: (id: string) => void;
  queryText: string;
  setQueryText: (value: string) => void;
  queryImage: File | null;
  setQueryImage: (file: File | null) => void;
  categoryId: string;
  setCategoryId: (id: string) => void;
  selectedLocationIds: string[];
  setSelectedLocationIds: (next: string[] | ((prev: string[]) => string[])) => void;
  foundFrom: string;
  setFoundFrom: (value: string) => void;
  foundUntil: string;
  setFoundUntil: (value: string) => void;
  includeUnknownDates: boolean | null;
  setIncludeUnknownDates: (value: boolean | null) => void;
  expanded: boolean;
  setExpanded: (value: boolean) => void;
  searchResponse: MatchingSearchResponse | null;
  querySnapshot: SearchQuerySnapshot | null;
  selectedCompareIds: string[];
  unavailableItemIds: Readonly<Record<string, true>>;
  liveCatalogById: Readonly<Record<string, CatalogItemDetail>>;
  recordSearchSuccess: (response: MatchingSearchResponse, snapshot: SearchQuerySnapshot) => void;
  clearSearchResults: () => void;
  clearSearchSession: () => void;
  toggleCompareCandidate: (itemId: string) => void;
  setCompareSelection: (itemIds: string[]) => void;
  markItemUnavailable: (itemId: string) => void;
  syncLiveCatalogDetail: (detail: CatalogItemDetail) => void;
  getBackToResultsHref: () => string;
}

const SearchSessionContext = createContext<SearchSessionContextValue | null>(null);

export function SearchSessionProvider({ children }: { children: ReactNode }) {
  const [activeTab, setActiveTab] = useState<SearchWorkspaceTab>("text");
  const [reportMode, setReportMode] = useState<MatchingMode>("combined");
  const [selectedReportId, setSelectedReportId] = useState("");
  const [queryText, setQueryText] = useState("");
  const [queryImage, setQueryImage] = useState<File | null>(null);

  const [categoryId, setCategoryId] = useState("");
  const [selectedLocationIds, setSelectedLocationIds] = useState<string[]>([]);
  const [foundFrom, setFoundFrom] = useState("");
  const [foundUntil, setFoundUntil] = useState("");
  const [includeUnknownDates, setIncludeUnknownDates] = useState<boolean | null>(null);
  const [expanded, setExpanded] = useState(false);

  const [searchResponse, setSearchResponse] = useState<MatchingSearchResponse | null>(null);
  const [querySnapshot, setQuerySnapshot] = useState<SearchQuerySnapshot | null>(null);
  const [selectedCompareIds, setSelectedCompareIds] = useState<string[]>([]);
  const [unavailableItemIds, setUnavailableItemIds] = useState<Record<string, true>>({});
  const [liveCatalogById, setLiveCatalogById] = useState<Record<string, CatalogItemDetail>>({});

  const recordSearchSuccess = useCallback(
    (response: MatchingSearchResponse, snapshot: SearchQuerySnapshot) => {
      setSearchResponse(response);
      setQuerySnapshot(snapshot);
      setUnavailableItemIds({});
      setLiveCatalogById({});
      setSelectedCompareIds(
        response.status === "matched" ? response.results.slice(0, 3).map((item) => item.itemId) : [],
      );
    },
    [],
  );

  const clearSearchResults = useCallback(() => {
    setSearchResponse(null);
    setQuerySnapshot(null);
    setSelectedCompareIds([]);
    setUnavailableItemIds({});
    setLiveCatalogById({});
  }, []);

  const clearSearchSession = useCallback(() => {
    setActiveTab("text");
    setReportMode("combined");
    setSelectedReportId("");
    setQueryText("");
    setQueryImage(null);
    setCategoryId("");
    setSelectedLocationIds([]);
    setFoundFrom("");
    setFoundUntil("");
    setIncludeUnknownDates(null);
    setExpanded(false);
    setSearchResponse(null);
    setQuerySnapshot(null);
    setSelectedCompareIds([]);
    setUnavailableItemIds({});
    setLiveCatalogById({});
  }, []);

  const toggleCompareCandidate = useCallback(
    (itemId: string) => {
      if (!searchResponse) return;
      const validIds = new Set(searchResponse.results.map((r) => r.itemId));
      if (!validIds.has(itemId) || unavailableItemIds[itemId]) return;

      setSelectedCompareIds((prev) => {
        const nextSet = new Set(prev.filter((id) => validIds.has(id) && !unavailableItemIds[id]));
        if (nextSet.has(itemId)) {
          nextSet.delete(itemId);
        } else {
          nextSet.add(itemId);
        }
        // Preserve backend result order strictly.
        return searchResponse.results.map((r) => r.itemId).filter((id) => nextSet.has(id));
      });
    },
    [searchResponse, unavailableItemIds],
  );

  const setCompareSelection = useCallback(
    (itemIds: string[]) => {
      if (!searchResponse) {
        setSelectedCompareIds([]);
        return;
      }
      const nextSet = new Set(itemIds);
      setSelectedCompareIds(
        searchResponse.results
          .map((r) => r.itemId)
          .filter((id) => nextSet.has(id) && !unavailableItemIds[id]),
      );
    },
    [searchResponse, unavailableItemIds],
  );

  const markItemUnavailable = useCallback((itemId: string) => {
    setUnavailableItemIds((prev) => (prev[itemId] ? prev : { ...prev, [itemId]: true }));
    setLiveCatalogById((prev) => {
      if (!(itemId in prev)) return prev;
      const next = { ...prev };
      delete next[itemId];
      return next;
    });
    setSelectedCompareIds((prev) => prev.filter((id) => id !== itemId));
  }, []);

  const syncLiveCatalogDetail = useCallback((detail: CatalogItemDetail) => {
    setUnavailableItemIds((prev) => {
      if (!prev[detail.publicId]) return prev;
      const next = { ...prev };
      delete next[detail.publicId];
      return next;
    });
    setLiveCatalogById((prev) => ({ ...prev, [detail.publicId]: detail }));
  }, []);

  const getBackToResultsHref = useCallback(() => {
    if (querySnapshot?.source === "report") {
      const next = new URLSearchParams({
        source: "report",
        mode: querySnapshot.mode,
      });
      if (querySnapshot.report?.publicId) {
        next.set("report", querySnapshot.report.publicId);
      }
      return `/search?${next.toString()}`;
    }
    if (querySnapshot?.mode) {
      return `/search?mode=${querySnapshot.mode}`;
    }
    if (activeTab === "report") {
      const next = new URLSearchParams({ source: "report", mode: reportMode });
      if (selectedReportId) next.set("report", selectedReportId);
      return `/search?${next.toString()}`;
    }
    return `/search?mode=${activeTab}`;
  }, [activeTab, querySnapshot, reportMode, selectedReportId]);

  const value = useMemo<SearchSessionContextValue>(
    () => ({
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
      clearSearchSession,
      toggleCompareCandidate,
      setCompareSelection,
      markItemUnavailable,
      syncLiveCatalogDetail,
      getBackToResultsHref,
    }),
    [
      activeTab,
      reportMode,
      selectedReportId,
      queryText,
      queryImage,
      categoryId,
      selectedLocationIds,
      foundFrom,
      foundUntil,
      includeUnknownDates,
      expanded,
      searchResponse,
      querySnapshot,
      selectedCompareIds,
      unavailableItemIds,
      liveCatalogById,
      recordSearchSuccess,
      clearSearchResults,
      clearSearchSession,
      toggleCompareCandidate,
      setCompareSelection,
      markItemUnavailable,
      syncLiveCatalogDetail,
      getBackToResultsHref,
    ],
  );

  return <SearchSessionContext.Provider value={value}>{children}</SearchSessionContext.Provider>;
}

export function useSearchSession(): SearchSessionContextValue {
  const ctx = useContext(SearchSessionContext);
  if (!ctx) {
    throw new Error("useSearchSession must be used inside SearchSessionProvider.");
  }
  return ctx;
}
