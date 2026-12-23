# Phase 5.7 Explanation — Live Item Verification, Comparison Memory & Gallery Safety

## 1. Why `/search/match/:itemId` Re-Checks the Backend Live

Matching results come from an AI search snapshot, whereas found-item availability can change seconds later (for example, staff mark an item returned, put a claim reservation on it, or revoke a photo preview). To avoid showing stale or revoked items, [MatchDetailPage.tsx](../../frontend/src/pages/MatchDetailPage.tsx) validates the item UUID and immediately fetches `GET /api/v1/catalog/{item}/` via [catalogApi.ts](../../frontend/src/api/catalogApi.ts) with `cache: "no-store"`.

- If the item is still publicly listed (`200`), its **live** descriptions and `previews` replace anything cached from the search step.
- If the catalog returns `404`, the page hides any old preview or text and renders `"This item is no longer available in the public archive."` with the claim button disabled — without revealing private staff reasons.

## 2. How Comparison Works Without Browser Storage or URLs

Navigating between `/search` and `/search/match/:itemId` uses [SearchSessionContext.tsx](../../frontend/src/features/search/SearchSessionContext.tsx) mounted inside [AppRoutes.tsx](../../frontend/src/routing/AppRoutes.tsx) keyed by your verified username:

- Moving from search results to an item detail and clicking **Back to possible matches** keeps your search results and uploaded reference `File` in React memory (zero `localStorage`, `sessionStorage`, or query-string data), avoiding unnecessary re-runs of OpenCLIP inference.
- Refreshing the browser tab (`F5`), opening a link directly, logging out, or switching users clears that RAM context immediately — in which case `/search/match/:itemId` still displays the live public item while honestly stating `"Comparison context unavailable"`.

## 3. Why Image Previews Use Strict Regex & `onError` Fallbacks

Public preview images in [PublicImageGallery.tsx](../../frontend/src/features/search/PublicImageGallery.tsx) are accepted only when matching `/item-images/public/<revision-uuid>/<image-uuid>/`. If a photo has been omitted (`previews: []`) or revoked on the server (`onError`), the gallery clears the broken image and renders an archival fallback card instead of caching or retrying private storage URLs.

## 4. Explicit Claim Entry (Never Auto-Claiming)

Clicking **Inspect & claim** or comparing up to 3 candidates side by side never submits an ownership claim automatically. Only clicking **Start ownership claim** navigates to `/owner/claims/new?item=<uuid>`, where Phase 5.9 will collect private ownership evidence for independent human verification by authorized staff.
