# Component Catalogue (Phase 5.2)

Reusable UI primitives live under [frontend/src/components/](../../frontend/src/components/) and share centralized design tokens from [tokens.css](../../frontend/src/styles/tokens.css), [typography.css](../../frontend/src/styles/typography.css), and [designTokens.ts](../../frontend/src/tokens/designTokens.ts).

## Barrel import

```ts
import {
  Alert,
  BrandMark,
  Breadcrumbs,
  Button,
  Card,
  Checkbox,
  ClaimSummaryCard,
  ConfirmationDialog,
  DataTable,
  Dialog,
  Drawer,
  EmptyState,
  ErrorBanner,
  ErrorState,
  FilterControls,
  Icon,
  IconButton,
  ImageFallback,
  ImagePreview,
  ImageUpload,
  Input,
  ItemCard,
  LinkButton,
  LoadingSpinner,
  MobileDataRow,
  NoMatchState,
  Pagination,
  PhotoGrid,
  RadioGroup,
  SearchField,
  SegmentedControl,
  Select,
  Skeleton,
  StatusBadge,
  Textarea,
  Toast,
  ToastRegion,
  Tooltip,
} from "../components";
```

---

## 1. Brand & Icons

- **`BrandMark`** ([BrandMark.tsx](../../frontend/src/components/brand/BrandMark.tsx))
  - Props: `compact?: boolean`, `iconOnly?: boolean`, `showTagline?: boolean`, `tone?: "default" | "inverse"`, `size?: number`, `className?: string`.
  - Renders the 4-corner Forest Ink / Archive White recognition frame SVG around a `#BA6747` terracotta diamond alongside Fraunces 600 `matchmaker.` wordmark and optional tagline (`"Every lost thing deserves a way home."`).
- **`Icon`** ([Icon.tsx](../../frontend/src/components/icons/Icon.tsx))
  - Props: `name: IconName`, `size?: number`, `label?: string`, `className?: string`, `style?: CSSProperties`.
  - Inline 1.8px stroke SVG icon set; sets `aria-hidden="true"` automatically when decorative (`label` omitted). Zero icon-font CDN dependency.

---

## 2. Actions

- **`Button`** ([Button.tsx](../../frontend/src/components/actions/Button.tsx))
  - Props: `variant?: "primary" | "secondary" | "tertiary" | "destructive" | "quiet"`, `size?: "sm" | "md" | "lg"`, `busy?: boolean`, `loadingText?: string`, `fullWidth?: boolean`, `leftIcon?: ReactNode`, `rightIcon?: ReactNode`, plus standard `ButtonHTMLAttributes`.
  - Guards against duplicate submissions when `busy` or `disabled` (`aria-busy="true"`, `disabled`). All interactive sizes keep `>= 44px` hit height.
- **`IconButton`** ([IconButton.tsx](../../frontend/src/components/actions/IconButton.tsx))
  - Props: `ariaLabel: string` (required), `icon: ReactNode`, `variant?: ActionVariant`, `busy?: boolean`.
  - Enforces a `44x44px` minimum accessible touch target.
- **`LinkButton`** ([LinkButton.tsx](../../frontend/src/components/actions/LinkButton.tsx))
  - Props: `variant`, `size`, `fullWidth`, `disabled`, `leftIcon`, `rightIcon`, plus anchor attributes.

---

## 3. Forms

- **`FormLabel`** ([FormLabel.tsx](../../frontend/src/components/forms/FormLabel.tsx)): Associates `<label htmlFor>` with visible `(Required)` or optional text cues.
- **`FieldError`** ([FieldError.tsx](../../frontend/src/components/forms/FieldError.tsx)): Icon + `role="alert"` inline validation message.
- **`FormField` / `useFieldMeta`** ([FormField.tsx](../../frontend/src/components/forms/FormField.tsx)): Shared ID/ARIA wiring (`aria-describedby` linking hint and error IDs, `aria-invalid`).
- **`Input`** ([Input.tsx](../../frontend/src/components/forms/Input.tsx)): Text, search, email, password, date, numeric input with optional `label`, `required`, `optionalText`, `hint`, `error`, `leftIcon`.
- **`Textarea`** ([Textarea.tsx](../../frontend/src/components/forms/Textarea.tsx)): Vertical resize control with `leading-ml-reading` (`1.65`) line height for Malayalam safety, optional `showCount` and `softMaxLength` (no silent truncation).
- **`Select`** ([Select.tsx](../../frontend/src/components/forms/Select.tsx)): Native `<select>` wrapper with custom pointer-events-none chevron, `options` array, and `FormField` error/hint integration.
- **`Checkbox`** ([Checkbox.tsx](../../frontend/src/components/forms/Checkbox.tsx)): `44px` minimum touch target wrapper, optional `description` and `error`.
- **`RadioGroup`** ([RadioGroup.tsx](../../frontend/src/components/forms/RadioGroup.tsx)): Native `<fieldset>` + `<legend>` radio group supporting `"plain"` and `"card"` layouts, vertical or horizontal.
- **`SearchField`** ([SearchField.tsx](../../frontend/src/components/forms/SearchField.tsx)): Multilingual search box (`English` / `മലയാളം` / `Manglish`) with accessible Clear button (restores focus to input) and optional submit button.

---

## 4. Content & Data Display

- **`Card`** ([Card.tsx](../../frontend/src/components/content/Card.tsx)): Archival surface container (`default` Archive White, `low` `#FAF8F3`, `interactive` subtle border hover, `accent` Terracotta Tint) with optional `header` and `footer`.
- **`StatusBadge`** ([StatusBadge.tsx](../../frontend/src/components/content/StatusBadge.tsx)): Tonal pill (`neutral | sage | success | warning | error | info`) pairing background tone with leading icon + visible label. Never displays invented percentages.
- **`ItemCard`** ([ItemCard.tsx](../../frontend/src/components/content/ItemCard.tsx)): Public-safe found-item summary card (`referenceCode`, `categoryLabel`, `title`, `headingAs?: "h2" | "h3" | "h4"`, `description`, `locationLabel`, sanitized `imageSrc`, `StatusBadge`, `actions`, optional `lang`).
- **`ClaimSummaryCard`** ([ClaimSummaryCard.tsx](../../frontend/src/components/content/ClaimSummaryCard.tsx)): Owner/staff claim card (`claimRef`, `itemTitle`, `headingAs`, `statusLabel`, `deskLabel`, `updatedLabel`, `note`, `actions`).
- **`DataTable`** ([DataTable.tsx](../../frontend/src/components/content/DataTable.tsx)) & **`MobileDataRow`** ([MobileDataRow.tsx](../../frontend/src/components/content/MobileDataRow.tsx)): Semantic `<table>` with `<caption>` and `<th scope="col">` above `768px` switching automatically (`responsiveMode="cards"`) to stacked `<dl>` mobile rows preserving actions below `768px`.
- **`Pagination`** ([Pagination.tsx](../../frontend/src/components/content/Pagination.tsx)): Keyboard-navigable pagination (`page`, `pageSize` defaulting to `25`, `totalItems`, `pageSizeOptions` `[25, 50, 100]`, truthful range summary, `aria-current="page"`).
- **`Breadcrumbs`** ([Breadcrumbs.tsx](../../frontend/src/components/content/Breadcrumbs.tsx)): `<nav aria-label="Breadcrumb"><ol>` marking the final breadcrumb `aria-current="page"`.
- **`FilterControls`** ([FilterControls.tsx](../../frontend/src/components/content/FilterControls.tsx)): Responsive filter toolbar with active filter count and explicit reset control.
- **`SegmentedControl`** ([SegmentedControl.tsx](../../frontend/src/components/content/SegmentedControl.tsx)): Pill container supporting `role="radiogroup"` or `role="tablist"` with roving `tabIndex` and `ArrowLeft`/`ArrowRight`/`Home`/`End` keyboard switching.

---

## 5. Overlays

- **`Dialog`** ([Dialog.tsx](../../frontend/src/components/overlays/Dialog.tsx)) & **`ConfirmationDialog`** ([ConfirmationDialog.tsx](../../frontend/src/components/overlays/ConfirmationDialog.tsx)): Shared `useModalBehavior` hook provides initial focus placement, `Tab`/`Shift+Tab` focus containment, `Escape` dismissal, body-scroll lock, and focus restoration to the triggering control on close.
- **`Drawer`** ([Drawer.tsx](../../frontend/src/components/overlays/Drawer.tsx)): Side panel on tablet/desktop (`placement="right"`) adapting cleanly to a bottom sheet (`max-height: 88dvh`) on mobile viewports (`<640px`), sharing the same focus trap and Escape restoration behavior.
- **`Tooltip`** ([Tooltip.tsx](../../frontend/src/components/overlays/Tooltip.tsx)): Accessible `role="tooltip"` connected via `aria-describedby` on hover/focus and dismissible with `Escape`.

---

## 6. Feedback & States

- **`Alert`** ([Alert.tsx](../../frontend/src/components/feedback/Alert.tsx)): Semantic status (`info`, `success`) or alert (`warning`, `error`) banner with icon, optional title, actions, and dismiss handler.
- **`Toast`** & **`ToastRegion`** ([Toast.tsx](../../frontend/src/components/feedback/Toast.tsx), [ToastRegion.tsx](../../frontend/src/components/feedback/ToastRegion.tsx)): Non-blocking `aria-live="polite"` notifications pinned at `--z-toast` (`60`).
- **`ErrorBanner`** ([ErrorBanner.tsx](../../frontend/src/components/feedback/ErrorBanner.tsx)): Error alert composed with optional retry CTA button.
- **`LoadingSpinner`** ([LoadingSpinner.tsx](../../frontend/src/components/feedback/LoadingSpinner.tsx)) & **`Skeleton`** ([Skeleton.tsx](../../frontend/src/components/feedback/Skeleton.tsx)): Accessible `aria-busy="true"` indeterminate progress indicators with calm copy and `prefers-reduced-motion` pause rules. Never displays invented % progress or fake AI reasoning.
- **`EmptyState`** ([EmptyState.tsx](../../frontend/src/components/feedback/EmptyState.tsx)) & **`ErrorState`** ([ErrorState.tsx](../../frontend/src/components/feedback/ErrorState.tsx)): Full-panel calm archival empty and recoverable error views.
- **`NoMatchState`** ([NoMatchState.tsx](../../frontend/src/components/feedback/NoMatchState.tsx)): Dedicated no-match guidance panel defaulting heading to exact `"No close match."` and listing calm recovery steps.

---

## 7. Image Primitives

- **`ImageFallback`** ([ImageFallback.tsx](../../frontend/src/components/images/ImageFallback.tsx)): Archival placeholder for missing, omitted, or failed images across `4/3`, `1/1`, and `16/9` ratios.
- **`ImagePreview`** ([ImagePreview.tsx](../../frontend/src/components/images/ImagePreview.tsx)): Renders sanitized derivative URLs or transient `File` object URLs inside optional four-corner Stitch viewfinder brackets (`recognitionFrame`). **Automatically revokes object URLs** (`URL.revokeObjectURL`) when the file changes or component unmounts, falls back to `ImageFallback` on load error, and never persists image data in Web Storage.
- **`ImageUpload`** ([ImageUpload.tsx](../../frontend/src/components/images/ImageUpload.tsx)): Single-file picker and dropzone using a semantic `<label htmlFor>` trigger, validating `0`-byte rejection, MIME allowlist (`image/jpeg`, `image/png`), and byte ceiling (`8 MiB`), surfacing clear `FieldError` feedback, flex-wrapped narrow-container preview bounds, and transient privacy notices.
- **`PhotoGrid`** ([PhotoGrid.tsx](../../frontend/src/components/images/PhotoGrid.tsx)): Responsive thumbnail grid with captions, status badge slots, and clean fallback tiles.

---

## 8. Layouts, Landing Media & Routing Primitives (Phase 5.3)

- **`ArchiveStillLifeFigure`** ([ArchiveStillLifeFigure.tsx](../../frontend/src/components/brand/ArchiveStillLifeFigure.tsx)): Original 800×600 vector archival illustration framed in the public landing hero pending upstream clearance of Stitch stock photography.
- **`PublicShell`** ([PublicShell.tsx](../../frontend/src/layouts/PublicShell.tsx)): Sticky `72px` desktop / `60px` mobile header, focus-trapped mobile `Drawer`, `#main-content` skip link target, and editorial footer.
- **`OwnerShell`** ([OwnerShell.tsx](../../frontend/src/layouts/OwnerShell.tsx)): `72px` desktop nav bar, `60px` mobile bar + secondary Drawer + fixed `64px` 4-item bottom nav (`Home`, `Search`, `Reports`, `Account`) with safe-area padding.
- **`StaffShell`** ([StaffShell.tsx](../../frontend/src/layouts/StaffShell.tsx)): `260px` desktop sidebar (explicit organization UUID context) + `64px` top bar adapting below `1024px` to a `60px` mobile header + Drawer + fixed `64px` bottom nav (`Desk`, `Catalog`, `Intake`, `Claims`).
- **`ProtectedRoute`** ([ProtectedRoute.tsx](../../frontend/src/routing/ProtectedRoute.tsx)), **`RouteEffects`** ([RouteEffects.tsx](../../frontend/src/routing/RouteEffects.tsx)), & **`RouteErrorBoundary`** ([RouteErrorBoundary.tsx](../../frontend/src/routing/RouteErrorBoundary.tsx)): Fail-closed session/org capability boundary, `document.title`/`aria-live` navigation announcement, and graceful route error fallback.

---

## 9. Search Comparison & Public Gallery Components (Phase 5.7)

- **`SearchSessionProvider` / `useSearchSession`** ([SearchSessionContext.tsx](../../frontend/src/features/search/SearchSessionContext.tsx)): Username-keyed in-memory session state preserving ranked search outputs, query/file snapshots, candidate compare selections, live catalog overrides, and `404` invalidations across `/search` <-> `/search/match/:itemId` without Web Storage or URL persistence.
- **`PublicImageGallery`** ([PublicImageGallery.tsx](../../frontend/src/features/search/PublicImageGallery.tsx)): Validated `/item-images/public/<uuid>/<uuid>/` preview stage with `onError` revocation clearing, `ImageFallback`, keyboard (`ArrowLeft`/`ArrowRight`/`Home`/`End`) thumbnail switcher, and accessible enlargement `Dialog`.
- **`CandidateComparisonPanel`** ([CandidateComparisonPanel.tsx](../../frontend/src/features/search/CandidateComparisonPanel.tsx)): Responsive `1–3` candidate side-by-side comparison grid preserving exact backend rank order with zero invented scores or unavailable claim links.

## 10. Staff archive inventory components (Phase 5.8)

- [Staff inventory API](../../frontend/src/api/staffInventoryApi.ts) validates UUIDs, current item status, pagination and exact scoped image/review paths, reusing same-origin fresh CSRF requests.
- [Staff dashboard and review queues](../../frontend/src/features/staff/StaffDashboardPage.tsx), [inventory table/gallery](../../frontend/src/features/staff/StaffInventoryPage.tsx) and [intake form](../../frontend/src/features/staff/StaffIntakePage.tsx) use existing typography, status badges, buttons, fields and pagination.
- [Staff item detail](../../frontend/src/features/staff/StaffItemDetailPage.tsx) separates private verification fields and custody metadata. [Photograph panel](../../frontend/src/features/staff/PhotographPanel.tsx) binds human approval to the displayed derivative token. [Publication panel](../../frontend/src/features/staff/PublicationPanel.tsx) renders safe reviewed text and guarded previews with revision-specific decisions.
- Shared local load/command hooks cancel on unmount and clear stale state; no private browser persistence. Reusable styling in [staff.module.css](../../frontend/src/features/staff/staff.module.css).

## 11. Claims & ownership verification components (Phase 5.9)

- [claimsApi.ts](../../frontend/src/api/claimsApi.ts) implements typed same-origin/`no-store` owner and staff claim API clients, duplicate-safe creation/retry primitives, bounded pagination helpers (`limit=25`), `VerificationLog` and `requests/` timestamp parsers, staff verification commands (`start`, `escalate`, `request-evidence`, `verify-independently`, `approve`, `reject`, `revoke`), and magic-byte PNG/JPEG validation (`detectImageMimeType`) for `application/octet-stream` (`X-Content-Type-Options: nosniff`) attachment responses.
- [EvidenceAttachmentViewer.tsx](../../frontend/src/features/claims/EvidenceAttachmentViewer.tsx) fetches protected claim attachments via `fetch(..., { credentials: "same-origin", cache: "no-store" })`, renders ephemeral `blob:` image previews with enlarged `Dialog` inspection and download, and revokes every object URL on attachment change or unmount.
- Owner workflows ([OwnerClaimNewPage.tsx](../../frontend/src/pages/OwnerClaimNewPage.tsx), [OwnerClaimsListPage.tsx](../../frontend/src/pages/OwnerClaimsListPage.tsx), [OwnerClaimDetailPage.tsx](../../frontend/src/pages/OwnerClaimDetailPage.tsx)) and staff verification workflows ([StaffClaimsPage.tsx](../../frontend/src/features/staff/StaffClaimsPage.tsx), [StaffClaimDetailPage.tsx](../../frontend/src/features/staff/StaffClaimDetailPage.tsx)) reuse [claims.module.css](../../frontend/src/features/claims/claims.module.css), `ConfirmationDialog`, `DataTable`, `Pagination`, `ImageUpload`, and `StatusBadge`.

## 12. Custody, handover & recovery components (Phase 5.10)

- [pickupsApi.ts](../../frontend/src/api/pickupsApi.ts) provides typed same-origin/`no-store`/fresh-CSRF clients for bounded pickup lists (`PICKUPS_PAGE_SIZE = 100`, `MAX_PICKUP_SCAN_PAGES = 5`), target resolution (`findOwnerPickupById`, `findStaffPickupById`), scheduling (`scheduleStaffPickup`), cancellation (`cancelStaffPickup` with `clear_approval` & strict payload allowlist), and atomic release completion (`completeStaffPickup` with strict `Boolean` flags and `observed_risk`), paired with `transferItemCustody` in [staffInventoryApi.ts](../../frontend/src/api/staffInventoryApi.ts).
- Staff custody transfer in [StaffItemDetailPage.tsx](../../frontend/src/features/staff/StaffItemDetailPage.tsx), staff handover scheduling/cancellation/partial-failure-safe rescheduling in [StaffHandoversPage.tsx](../../frontend/src/features/staff/StaffHandoversPage.tsx), and in-person release verification in [StaffHandoverReleasePage.tsx](../../frontend/src/features/staff/StaffHandoverReleasePage.tsx) enforce location staleness, elevated-risk independent review, and `held`-only transfer checks cleanly using existing `Dialog`, `ConfirmationDialog`, `DataTable`, `Pagination`, `RadioGroup`, and `Checkbox` primitives.
- Owner recovery surfaces ([OwnerHandoverDetailPage.tsx](../../frontend/src/pages/OwnerHandoverDetailPage.tsx) and [OwnerRecoveryHistoryPage.tsx](../../frontend/src/pages/OwnerRecoveryHistoryPage.tsx)) present collection instructions, claim/report links, and completed return history honestly without unsupported OTPs, QR codes, courier delivery, or client-side reschedule requests.
