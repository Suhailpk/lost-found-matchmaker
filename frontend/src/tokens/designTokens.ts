/**
 * Typed programmatic design tokens and shared UI limits aligned with
 * docs/frontend/DESIGN_SYSTEM_SPEC.md and backend matching constraints.
 */

export const BRAND = {
  wordmark: "matchmaker.",
  fullName: "Lost & Found Matchmaker",
  tagline: "Every lost thing deserves a way home.",
  aesthetic: "Rediscover x The Archive",
} as const;

export const COLOR_TOKENS = {
  forestInk: "#1D4035",
  warmCanvas: "#F5F2E9",
  burntTerracotta: "#BA6747",
  archiveWhite: "#FFFFFF",
  graphite: "#242925",
  mutedSage: "#DCE4D7",
  stone: "#D3D5CB",
  primaryHover: "#13362C",
  secondary: "#426559",
  tertiary: "#94492C",
  terracottaTint: "#FFEDE7",
  onTerracottaTint: "#591D03",
  surfaceLow: "#FAF8F3",
  surfaceHigh: "#EAE6DA",
  onSurfaceVariant: "#434843",
  outline: "#737873",
  placeholder: "#666B66",
  success: "#28714D",
  successContainer: "#D2F9E9",
  onSuccessContainer: "#002118",
  warning: "#A96A16",
  onWarning: "#080A09",
  warningContainer: "#FEF3C7",
  onWarningContainer: "#591D03",
  error: "#B42318",
  errorContainer: "#FFEDEA",
  onErrorContainer: "#690005",
  information: "#32678A",
  informationContainer: "#E0F2FE",
  onInformationContainer: "#161D1A",
} as const;

export const SPACING_SCALE_PX = [4, 8, 12, 16, 24, 32, 48, 64, 96, 128] as const;

export const RADIUS_SCALE_PX = {
  sm: 6,
  default: 8,
  md: 12,
  lg: 16,
  full: 9999,
} as const;

export const BREAKPOINTS_PX = {
  xs: 320,
  sm: 640,
  md: 768,
  lg: 1024,
  xl: 1280,
  "2xl": 1440,
} as const;

export const MOTION_DURATION_MS = {
  press: 100,
  hover: 150,
  state: 190,
  modalDrawer: 240,
  entrance: 280,
  resultStagger: 40,
  recoverySuccess: 420,
  buttonPress: 100,
  photoHover: 150,
  pageReveal: 280,
  photoPreview: 280,
} as const;

export const IMAGE_QUERY_CONSTRAINTS = {
  acceptedMimeTypes: ["image/jpeg", "image/png"] as const,
  maxBytes: 8 * 1024 * 1024, // 8 MiB
  maxPixels: 12_000_000,
  maxEdgePx: 6000,
} as const;

export const PAGINATION_DEFAULTS = {
  defaultPageSize: 25,
  maxPageSize: 100,
  pageSizeOptions: [25, 50, 100] as const,
} as const;

export const QUERY_COPY = {
  maxTextChars: 512,
  noCloseMatchHeading: "No close match.",
  aiNotice:
    "AI matching is a local search aid returning up to three possible matches. Staff verify ownership before releasing an item.",
} as const;
