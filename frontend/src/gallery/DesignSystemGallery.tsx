import { useState } from "react";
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
  ImagePreview,
  ImageUpload,
  Input,
  ItemCard,
  LinkButton,
  LoadingSpinner,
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
  ToastRegion,
  Tooltip,
  type DataTableColumn,
  type ToastItem,
} from "../components";
import {
  COLOR_TOKENS,
  PAGINATION_DEFAULTS,
  QUERY_COPY,
  SPACING_SCALE_PX,
} from "../tokens/designTokens";
import styles from "./DesignSystemGallery.module.css";

interface SampleInventoryRow {
  ref: string;
  item: string;
  category: string;
  location: string;
  custody: "In Custody" | "Reserved";
  publication: "Published" | "Draft";
}

const SAMPLE_ROWS: SampleInventoryRow[] = [
  {
    ref: "ARC-0418",
    item: "Brass-cased wristwatch (olive strap)",
    category: "Watches",
    location: "North Courtyard",
    custody: "In Custody",
    publication: "Published",
  },
  {
    ref: "ARC-0411",
    item: "കറുത്ത ലെതർ വാലറ്റ് (Black bifold wallet)",
    category: "Wallets",
    location: "Central Library",
    custody: "In Custody",
    publication: "Published",
  },
  {
    ref: "ARC-0404",
    item: "Transparent steel-cap water bottle",
    category: "Bottles",
    location: "Main Auditorium",
    custody: "Reserved",
    publication: "Draft",
  },
];

const SWATCHES = [
  { name: "Forest Ink", token: "--color-forest-ink", hex: COLOR_TOKENS.forestInk },
  { name: "Warm Canvas", token: "--color-warm-canvas", hex: COLOR_TOKENS.warmCanvas },
  { name: "Burnt Terracotta (Accent)", token: "--color-burnt-terracotta", hex: COLOR_TOKENS.burntTerracotta },
  { name: "Tertiary (Text Safe)", token: "--color-tertiary", hex: COLOR_TOKENS.tertiary },
  { name: "Archive White", token: "--color-archive-white", hex: COLOR_TOKENS.archiveWhite },
  { name: "Graphite", token: "--color-graphite", hex: COLOR_TOKENS.graphite },
  { name: "Muted Sage", token: "--color-muted-sage", hex: COLOR_TOKENS.mutedSage },
  { name: "Stone (Divider)", token: "--color-stone", hex: COLOR_TOKENS.stone },
  { name: "Outline (Control)", token: "--color-outline", hex: COLOR_TOKENS.outline },
  { name: "Success", token: "--color-success", hex: COLOR_TOKENS.success },
  { name: "Warning", token: "--color-warning", hex: COLOR_TOKENS.warning },
  { name: "Error", token: "--color-error", hex: COLOR_TOKENS.error },
];

const SVG_PLACEHOLDER_PHOTO =
  "data:image/svg+xml," +
  encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="#EAE6DA"/><rect x="120" y="95" width="160" height="110" rx="14" fill="#1D4035" opacity="0.16"/><circle cx="200" cy="150" r="36" fill="none" stroke="#1D4035" stroke-width="5"/><rect x="193" y="143" width="14" height="14" rx="3" transform="rotate(45 200 150)" fill="#BA6747"/></svg>`,
  );

/**
 * Isolated development-only Design System Gallery (Phase 5.2).
 * Tree-shaken out of production builds (`import.meta.env.DEV` gate).
 */
export function DesignSystemGallery() {
  const [searchQuery, setSearchQuery] = useState("കറുത്ത കുട (black umbrella)");
  const [segment, setSegment] = useState<"text" | "photo" | "combined">("text");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [checkedConsent, setCheckedConsent] = useState(true);
  const [radioMode, setRadioMode] = useState("english");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState<number>(PAGINATION_DEFAULTS.defaultPageSize);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [busyDemo, setBusyDemo] = useState(false);

  const columns: DataTableColumn<SampleInventoryRow>[] = [
    {
      key: "ref",
      header: "Reference",
      renderCell: (r) => <span className="type-mono-sm">{r.ref}</span>,
    },
    {
      key: "item",
      header: "Item",
      renderCell: (r) => <span lang="ml">{r.item}</span>,
    },
    { key: "category", header: "Category", renderCell: (r) => r.category },
    { key: "location", header: "Location", renderCell: (r) => r.location },
    {
      key: "custody",
      header: "Custody",
      renderCell: (r) => (
        <StatusBadge
          label={r.custody}
          tone={r.custody === "In Custody" ? "sage" : "warning"}
        />
      ),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      hideInMobileFields: true,
      renderCell: (r) => (
        <Button variant="secondary" size="sm" onClick={() => setDrawerOpen(true)}>
          Inspect {r.ref}
        </Button>
      ),
    },
  ];

  function addToast(tone: ToastItem["tone"], title: string, message: string) {
    setToasts((prev) => [...prev, { id: `${Date.now()}-${prev.length}`, tone, title, message }]);
  }

  return (
    <div className={styles.page}>
      <a href="#gallery-main" className="skip-link">
        Skip to component specimens
      </a>

      <header className={styles.header}>
        <div className={styles.headerInner}>
          <BrandMark showTagline />
          <div className={styles.rowWrap}>
            <StatusBadge label="Dev Gallery Only" tone="info" icon="info" />
            <LinkButton href="/" variant="secondary" size="sm">
              Landing Page
            </LinkButton>
            <LinkButton href="/__dev/diagnostics" variant="quiet" size="sm">
              Diagnostics
            </LinkButton>
          </div>
        </div>
      </header>

      <main id="gallery-main" className={styles.main}>
        <section className={styles.hero}>
          <span className="type-mono-sm" style={{ color: "var(--color-tertiary)" }}>
            PHASE 5.2 • DESIGN SYSTEM &amp; UI PRIMITIVES
          </span>
          <h1 className="type-display-lg">Rediscover × The Archive</h1>
          <p className="type-body-lg" style={{ maxWidth: "65ch", color: "var(--color-on-surface-variant)" }}>
            Interactive component gallery running strictly in Vite development mode. Verified
            English, Malayalam (<span lang="ml">മലയാളം</span>), and Manglish typography with
            self-hosted OFL typefaces.
          </p>
        </section>

        {/* 1. Brand & Palette */}
        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <h2 className="type-headline-md">1. Brand &amp; Palette Tokens</h2>
            <span className="type-mono-sm">WCAG 2.2 AA CHECKED</span>
          </div>
          <div className={styles.grid2}>
            <div className={styles.panel}>
              <BrandMark showTagline />
              <div style={{ backgroundColor: "var(--color-forest-ink)", padding: "16px", borderRadius: "8px" }}>
                <BrandMark tone="inverse" showTagline />
              </div>
              <div className={styles.rowWrap}>
                <BrandMark iconOnly />
                <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                  Standalone recognition frame mark (28×28)
                </span>
              </div>
            </div>
            <div className={styles.panel}>
              <h3 className="type-title-md">Spacing Scale (4px – 128px)</h3>
              <div className={styles.spacingList}>
                {SPACING_SCALE_PX.slice(0, 7).map((px) => (
                  <div key={px} className={styles.spacingRow}>
                    <span className="type-mono-sm" style={{ minWidth: "48px" }}>
                      {px}px
                    </span>
                    <div className={styles.spacingBar} style={{ width: `${px}px` }} />
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className={styles.swatchGrid}>
            {SWATCHES.map((s) => (
              <div key={s.token} className={styles.swatchCard}>
                <div className={styles.swatchColor} style={{ backgroundColor: s.hex }} />
                <div className={styles.swatchMeta}>
                  <span className="type-label-lg">{s.name}</span>
                  <span className="type-mono-sm">{s.hex}</span>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* 2. Typography & Multilingual */}
        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <h2 className="type-headline-md">2. Typography &amp; Malayalam Support</h2>
            <span className="type-mono-sm">FRAUNCES • MANROPE • IBM PLEX MONO • NOTO SANS MALAYALAM</span>
          </div>
          <div className={styles.panel}>
            <div className={styles.typeSpecimen}>
              <span className="type-mono-sm">headline-lg</span>
              <span className="type-headline-lg">Every lost thing deserves a way home.</span>
            </div>
            <div className={styles.typeSpecimen}>
              <span className="type-mono-sm">headline-md • Malayalam</span>
              <span className="type-headline-md" lang="ml">
                കാണാതായ വസ്തുക്കൾ സുരക്ഷിതമായി കണ്ടെത്താം
              </span>
            </div>
            <div className={styles.typeSpecimen}>
              <span className="type-mono-sm">body-md • Mixed Malayalam / English / Manglish</span>
              <p className="type-body-md" lang="ml">
                കറുത്ത ബാഗ് (Karutha leather laptop bag) with silver zipper found near Central Library desk.
              </p>
            </div>
            <div className={styles.typeSpecimen} style={{ borderBottom: 0 }}>
              <span className="type-mono-sm">mono-md • Archive IDs &amp; Counters</span>
              <span className="type-mono-md">ARC-2026-0418 • REF-99012 • 01–25 OF 128</span>
            </div>
          </div>
        </section>

        {/* 3. Actions */}
        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <h2 className="type-headline-md">3. Actions</h2>
          </div>
          <div className={styles.panel}>
            <div className={styles.rowWrap}>
              <Button variant="primary" onClick={() => addToast("success", "Action triggered", "Primary button works.")}>
                Primary CTA
              </Button>
              <Button variant="secondary" leftIcon={<Icon name="search" size={16} />}>
                Secondary
              </Button>
              <Button variant="tertiary">Tertiary</Button>
              <Button variant="destructive">Destructive</Button>
              <Button variant="quiet">Quiet</Button>
              <Button
                variant="primary"
                busy={busyDemo}
                loadingText="Submitting..."
                onClick={() => {
                  setBusyDemo(true);
                  setTimeout(() => setBusyDemo(false), 1200);
                }}
              >
                Test Busy State
              </Button>
              <Button variant="secondary" disabled>
                Disabled
              </Button>
              <IconButton
                ariaLabel="Open inspection menu"
                variant="secondary"
                icon={<Icon name="menu" size={18} />}
                onClick={() => setDrawerOpen(true)}
              />
              <LinkButton href="#gallery-main" variant="quiet">
                Anchor LinkButton
              </LinkButton>
            </div>
          </div>
        </section>

        {/* 4. Forms */}
        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <h2 className="type-headline-md">4. Form Controls &amp; Validation</h2>
          </div>
          <div className={styles.grid2}>
            <div className={styles.panel}>
              <SearchField
                label="Multilingual Search"
                value={searchQuery}
                onChange={setSearchQuery}
                onSubmitSearch={() => addToast("info", "Search queued", `Query: ${searchQuery}`)}
                hint="Supports English, Malayalam, and Manglish up to 512 chars."
              />
              <Input
                label="Distinguishing item title"
                required
                placeholder="e.g. Olive strap field watch"
                hint="Avoid including sensitive ID or card numbers."
              />
              <Input
                label="Serial / mark with validation error"
                defaultValue="12"
                error="Enter a clear serial or mark description."
              />
              <Select
                label="Custody location"
                optionalText="(Optional)"
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
                options={[
                  { value: "all", label: "All public custody locations" },
                  { value: "library", label: "Central Library Desk" },
                  { value: "auditorium", label: "Main Auditorium" },
                ]}
              />
            </div>

            <div className={styles.panel}>
              <Textarea
                label="Description (English or Malayalam)"
                placeholder="Describe color, fabric, scratches..."
                defaultValue="തവിട്ടുനിറമുള്ള വാലറ്റ് (brown leather wallet) with torn corner"
                showCount
                softMaxLength={QUERY_COPY.maxTextChars}
              />
              <RadioGroup
                name="lang-mode"
                legend="Preferred notice language"
                value={radioMode}
                onChange={setRadioMode}
                orientation="horizontal"
                options={[
                  { value: "english", label: "English" },
                  { value: "malayalam", label: "മലയാളം (Malayalam)" },
                  { value: "bilingual", label: "Both" },
                ]}
              />
              <Checkbox
                label="Acknowledge staff verification requirement"
                description="AI results are possible matches only; ownership must be verified in person."
                checked={checkedConsent}
                onChange={(e) => setCheckedConsent(e.target.checked)}
              />
            </div>
          </div>
        </section>

        {/* 5. Content & Data Display */}
        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <h2 className="type-headline-md">5. Content, Cards, Tables &amp; Navigation</h2>
          </div>

          <div className={styles.panel}>
            <Breadcrumbs
              items={[
                { label: "Archive", href: "#gallery-main" },
                { label: "Central Desk", href: "#gallery-main" },
                { label: "Found Inventory" },
              ]}
            />
            <div className={styles.rowWrap}>
              <SegmentedControl
                ariaLabel="Search mode selector"
                mode="tablist"
                value={segment}
                onChange={setSegment}
                options={[
                  { value: "text", label: "Text", icon: <Icon name="notes" size={16} /> },
                  { value: "photo", label: "Photo", icon: <Icon name="photo" size={16} /> },
                  { value: "combined", label: "Combined", icon: <Icon name="layers" size={16} /> },
                ]}
              />
              <StatusBadge label="In Custody" tone="sage" />
              <StatusBadge label="Verified Handover" tone="success" />
              <StatusBadge label="Reserved" tone="warning" />
              <StatusBadge label="Withdrawn" tone="error" />
            </div>

            <FilterControls
              ariaLabel="Gallery sample filters"
              activeCount={categoryFilter === "all" ? 0 : 1}
              onReset={() => setCategoryFilter("all")}
            >
              <Select
                label="Desk zone"
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
                options={[
                  { value: "all", label: "All zones" },
                  { value: "library", label: "Central Library" },
                ]}
              />
              <Input label="Found from" type="date" />
            </FilterControls>
          </div>

          <div className={styles.grid3}>
            <ItemCard
              referenceCode="ARC-0418"
              categoryLabel="Watches"
              title="Brass-cased field watch"
              description="Olive woven canvas strap with brushed brass bezel. Recovered intact."
              locationLabel="North Courtyard • Logged in custody"
              imageSrc={SVG_PLACEHOLDER_PHOTO}
              statusLabel="In Custody"
              statusTone="sage"
              actions={
                <Button size="sm" onClick={() => setDrawerOpen(true)}>
                  Inspect &amp; claim
                </Button>
              }
            />
            <ItemCard
              referenceCode="ARC-0411"
              categoryLabel="Wallets"
              title="കറുത്ത വാലറ്റ് (Black Wallet)"
              description="ടൈപ്പ് ചെയ്ത പഴയ ലെതർ വാലറ്റ്. No public photo exception."
              locationLabel="Central Library • Logged in custody"
              lang="ml"
              statusLabel="Text Only"
              statusTone="info"
              actions={
                <Button variant="secondary" size="sm" onClick={() => setDialogOpen(true)}>
                  Inspect details
                </Button>
              }
            />
            <ClaimSummaryCard
              claimRef="CLM-0192"
              itemTitle="Brass-cased field watch"
              statusLabel="Under Staff Review"
              statusTone="warning"
              deskLabel="Central Desk • North Courtyard"
              updatedLabel="Updated 2h ago"
              note="Bring identity documentation during verification desk hours."
              actions={
                <Button variant="quiet" size="sm" onClick={() => setConfirmOpen(true)}>
                  Withdraw claim
                </Button>
              }
            />
          </div>

          <DataTable
            caption="Found-item inventory sample table"
            columns={columns}
            rows={SAMPLE_ROWS}
            getRowKey={(r) => r.ref}
            getMobileTitle={(r) => r.item}
            getMobileBadge={(r) => (
              <StatusBadge
                label={r.custody}
                tone={r.custody === "In Custody" ? "sage" : "warning"}
              />
            )}
            getMobileActions={(r) => (
              <Button variant="secondary" size="sm" onClick={() => setDrawerOpen(true)}>
                Inspect {r.ref}
              </Button>
            )}
          />

          <Pagination
            page={page}
            pageSize={pageSize}
            totalItems={128}
            onPageChange={setPage}
            onPageSizeChange={(next) => {
              setPageSize(next);
              setPage(1);
            }}
          />
        </section>

        {/* 6. Overlays & Feedback & Images */}
        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <h2 className="type-headline-md">6. Overlays, Feedback &amp; Image Primitives</h2>
          </div>

          <div className={styles.panel}>
            <div className={styles.rowWrap}>
              <Button onClick={() => setDialogOpen(true)}>Open Dialog</Button>
              <Button variant="destructive" onClick={() => setConfirmOpen(true)}>
                Open ConfirmationDialog
              </Button>
              <Button variant="secondary" onClick={() => setDrawerOpen(true)}>
                Open Responsive Drawer
              </Button>
              <Tooltip content="Focus and Escape dismissible archival tooltip.">
                <Button variant="quiet">Hover or focus for Tooltip</Button>
              </Tooltip>
              <Button
                variant="tertiary"
                onClick={() =>
                  addToast(
                    "success",
                    "Transient query cleared",
                    "Temporary photo references are never saved.",
                  )
                }
              >
                Push Toast
              </Button>
            </div>

            <div className={styles.grid2}>
              <Alert tone="info" title="Pilot AI Notice">
                {QUERY_COPY.aiNotice}
              </Alert>
              <Alert tone="warning" title="Verification Conflict">
                Another archivist updated this custody record. Refresh before editing.
              </Alert>
              <ErrorBanner
                message="Could not reach the archive search service. Check your connection and retry."
                onRetry={() => addToast("info", "Retrying...", "Check triggered.")}
              />
              <Card padding="compact">
                <LoadingSpinner label="Searching eligible custody items..." />
                <Skeleton count={2} />
              </Card>
            </div>

            <div className={styles.grid3}>
              <NoMatchState
                actions={
                  <Button variant="secondary" size="sm">
                    Adjust filters
                  </Button>
                }
              />
              <EmptyState
                eyebrow="Desk Catalog"
                title="No pending claims"
                description="All submitted ownership claims for your desk have been reviewed."
              />
              <ErrorState
                description="Your session expired while inspecting custody history."
                onRetry={() => addToast("info", "Session check", "Re-authentication prompt.")}
              />
            </div>
          </div>

          <div className={styles.grid2}>
            <div className={styles.panel}>
              <ImageUpload
                label="Transient Query Photo (JPEG/PNG <= 8 MiB)"
                value={uploadFile}
                onChange={setUploadFile}
              />
            </div>
            <div className={styles.panel}>
              <h3 className="type-title-md">PhotoGrid &amp; Viewfinder Frame</h3>
              <ImagePreview
                src={SVG_PLACEHOLDER_PHOTO}
                alt="Sanitized gallery frame sample"
                recognitionFrame
                caption="Public derivative specimen inside recognition frame."
              />
              <PhotoGrid
                items={[
                  {
                    id: "p1",
                    src: SVG_PLACEHOLDER_PHOTO,
                    alt: "Primary approved angle",
                    caption: "Primary angle",
                    badge: <StatusBadge label="Approved" tone="success" />,
                  },
                  {
                    id: "p2",
                    src: null,
                    alt: "Missing secondary angle",
                    caption: "Pending sanction",
                    badge: <StatusBadge label="Pending" tone="neutral" />,
                  },
                ]}
              />
            </div>
          </div>
        </section>
      </main>

      <Dialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        title="Item Custody Preview"
        description="Keyboard trapped modal with Escape and trigger focus restoration."
        footer={
          <>
            <Button variant="secondary" onClick={() => setDialogOpen(false)}>
              Close
            </Button>
            <Button onClick={() => setDialogOpen(false)}>Continue</Button>
          </>
        }
      >
        <p className="type-body-md">
          Public catalog records expose only sanitized photos and general custody zone labels.
        </p>
      </Dialog>

      <ConfirmationDialog
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        onConfirm={() => {
          setConfirmOpen(false);
          addToast("info", "Confirmed", "Confirmation action completed.");
        }}
        tone="destructive"
        title="Withdraw claim CLM-0192?"
        description="Withdrawing closes this claim request. Staff will be notified immediately."
        confirmLabel="Withdraw claim"
      />

      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title="Found Item Summary • ARC-0418"
        description="Drawer adapts cleanly between side panel (desktop) and bottom sheet (mobile)."
        footer={
          <Button variant="primary" onClick={() => setDrawerOpen(false)}>
            Done
          </Button>
        }
      >
        <p className="type-body-md">
          Found near North Courtyard. In-person ownership verification required before release.
        </p>
      </Drawer>

      <ToastRegion
        toasts={toasts}
        onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))}
      />
    </div>
  );
}
