import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../src/App";
import {
  EN_MESSAGES,
  I18nProvider,
  ML_MESSAGES,
  clearMissingTranslationKeys,
  formatLocaleCalendarDate,
  formatLocaleDateTime,
  formatLocaleNumber,
  localizedBiText,
  missingTranslationKeys,
  useI18n,
} from "../src/i18n";

const ORG = "11111111-1111-4111-8111-111111111111";
const SITE = "22222222-2222-4222-8222-222222222222";
const CAT_WALLET = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const RPT_OPEN = "33333333-3333-4333-8333-333333333333";
const CLM_1 = "44444444-4444-4444-8444-444444444444";
const ITEM_1 = "55555555-5555-4555-8555-555555555555";
const PKP_1 = "66666666-6666-4666-8666-666666666666";

const STAFF_IDENTITY = {
  user: {
    username: "ananya",
    email: "ananya@example.test",
    first_name: "Ananya",
    last_name: "Nair",
    display_name: "Ananya Nair",
  },
  capabilities: {
    can_use_owner_workspace: true,
    organizations: [
      {
        public_id: ORG,
        name: "Central Campus Archive",
        role: "staff",
        can_use_staff_workspace: true,
        can_manage_organization: false,
      },
    ],
  },
};

function jsonResponse(data: unknown, status = 200) {
  return new Response(status === 204 ? null : JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function pageOf<T>(results: T[]) {
  return { count: results.length, next: null, previous: null, results };
}

function installTestServer(options: { authenticated?: boolean } = {}) {
  const authenticated = options.authenticated ?? true;
  const searchBodies: unknown[] = [];

  const spy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);

    if (url.includes("/auth/me/")) {
      return authenticated
        ? jsonResponse(STAFF_IDENTITY)
        : jsonResponse({ detail: "Authentication credentials were not provided." }, 401);
    }
    if (url.includes("/auth/csrf/")) {
      return jsonResponse({ csrf_token: "phase512-csrf-token" });
    }
    if (url.includes("/categories/")) {
      return jsonResponse(
        pageOf([{ public_id: CAT_WALLET, name_en: "Wallets & Cases", name_ml: "വാലറ്റുകൾ" }]),
      );
    }
    if (url.includes("/locations/lost/") || url.includes("/assigned-locations/")) {
      return jsonResponse(
        pageOf([
          {
            public_id: SITE,
            name: "Main Library Desk",
            code: "LIB",
            label: "Central Library Desk",
            public_label: "Central Library Desk",
            organization: "Central Campus Archive",
          },
        ]),
      );
    }
    if (url.includes("/lost-reports/")) {
      return jsonResponse(
        pageOf([
          {
            public_id: RPT_OPEN,
            status: "open",
            category: CAT_WALLET,
            description_en: "Brown leather bifold wallet",
            description_ml: "തവിട്ട് ലെതർ വാലറ്റ്",
            lost_from: "2026-12-01",
            lost_until: "2026-12-02",
            locations: [{ public_id: SITE, label: "Central Library Desk" }],
            created_at: "2026-12-03T09:30:00Z",
            updated_at: "2026-12-03T10:00:00Z",
          },
        ]),
      );
    }
    if (url.includes("/owner/claims/") || url.includes("/claims/?")) {
      return jsonResponse(
        pageOf([
          {
            public_id: CLM_1,
            found_item: ITEM_1,
            lost_report: RPT_OPEN,
            status: "submitted",
            created_at: "2026-12-04T08:00:00Z",
            updated_at: "2026-12-04T09:00:00Z",
          },
        ]),
      );
    }
    if (url.includes("/owner/pickups/") || url.includes("/pickups/?")) {
      return jsonResponse(
        pageOf([
          {
            public_id: PKP_1,
            claim: CLM_1,
            location: SITE,
            status: "scheduled",
            scheduled_for: "2026-12-28T11:00:00Z",
            completed_at: null,
          },
        ]),
      );
    }
    if (url.includes("/catalog/items/")) {
      return jsonResponse({
        item_id: ITEM_1,
        description_en: "Brown stitched wallet",
        description_ml: "തവിട്ട് തുന്നലുള്ള വാലറ്റ്",
        category: { public_id: CAT_WALLET, name_en: "Wallets & Cases", name_ml: "വാലറ്റുകൾ" },
        location: { label: "Central Library Desk" },
        previews: [],
      });
    }
    if (url.includes("/matching/search/") && init?.method === "POST") {
      const raw = init.body;
      searchBodies.push(typeof raw === "string" ? JSON.parse(raw) : raw);
      return jsonResponse({
        query_mode: "text_only",
        no_match: true,
        message: "No close match.",
        candidates: [],
      });
    }
    if (url.includes(`/staff/${ORG}/items/`)) {
      return jsonResponse(
        pageOf([
          {
            public_id: ITEM_1,
            status: "listed",
            category: CAT_WALLET,
            description_en: "Brown stitched wallet",
            description_ml: "തവിട്ട് തുന്നലുള്ള വാലറ്റ്",
            created_at: "2026-12-02T10:00:00Z",
            received_at: "2026-12-02T10:00:00Z",
            found_on: "2026-12-01",
            found_location: null,
            found_location_hint: "",
            custody_location: SITE,
          },
        ]),
      );
    }
    if (url.includes("/publication-reviews/") || url.includes("/found-reports/")) {
      return jsonResponse(pageOf([]));
    }
    return jsonResponse({}, 404);
  });

  return { spy, searchBodies };
}

function extractPlaceholders(value: string): string[] {
  return [...value.matchAll(/\{\{(\w+)\}\}/g)].map((m) => m[1]).sort();
}

async function expectNoAxeViolations(container: HTMLElement) {
  // jsdom lacks computed CSS layout/colors for custom properties; color contrast is checked numerically + live in Chromium.
  const results = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(results.violations).toEqual([]);
}

afterEach(() => {
  localStorage.clear();
  document.documentElement.lang = "en";
  document.documentElement.dir = "ltr";
  clearMissingTranslationKeys();
  vi.restoreAllMocks();
});

describe("Phase 5.12 — Localization architecture, parity, formatting, and accessibility", () => {
  it("enforces complete EN <-> ML dictionary key parity, non-empty strings, and placeholder parity", () => {
    const enKeys = Object.keys(EN_MESSAGES).sort();
    const mlKeys = Object.keys(ML_MESSAGES).sort();

    expect(enKeys.length).toBeGreaterThan(300);
    expect(mlKeys).toEqual(enKeys);

    for (const key of enKeys) {
      const k = key as keyof typeof EN_MESSAGES;
      const enVal = EN_MESSAGES[k].trim();
      const mlVal = ML_MESSAGES[k].trim();

      expect(enVal.length, `Missing EN text for ${key}`).toBeGreaterThan(0);
      expect(mlVal.length, `Missing ML text for ${key}`).toBeGreaterThan(0);
      expect(enVal).not.toMatch(/\b(TODO|TBD)\b/i);
      expect(mlVal).not.toMatch(/\b(TODO|TBD)\b/i);

      expect(
        extractPlaceholders(mlVal),
        `Placeholder mismatch between EN and ML for ${key}`,
      ).toEqual(extractPlaceholders(enVal));
    }
  });

  it("tracks missing dynamic translation keys predictably and falls back to English", () => {
    clearMissingTranslationKeys();

    function Probe() {
      const { t, translateDynamicKey, tp } = useI18n();
      return (
        <div>
          <span data-testid="dynamic-known">{translateDynamicKey("status.claim.approved", "Fallback")}</span>
          <span data-testid="dynamic-missing">{translateDynamicKey("status.claim.never_added", "Default EN")}</span>
          <span data-testid="key-missing">{t("missing.key.probe" as never)}</span>
          <span data-testid="plural-one">{tp("pagination.activeFilters", "pagination.activeFiltersPlural", 1, { count: 1 })}</span>
          <span data-testid="plural-many">{tp("pagination.activeFilters", "pagination.activeFiltersPlural", 3, { count: 3 })}</span>
          <span data-testid="interp">{t("common.unavailableLocation", { code: "ABC" })}</span>
        </div>
      );
    }

    render(
      <I18nProvider initialLocale="ml">
        <Probe />
      </I18nProvider>,
    );

    expect(screen.getByTestId("dynamic-known")).toHaveTextContent("അംഗീകരിച്ചു");
    expect(screen.getByTestId("dynamic-missing")).toHaveTextContent("Default EN");
    expect(screen.getByTestId("key-missing")).toHaveTextContent("missing.key.probe");
    expect(missingTranslationKeys.has("ml:missing.key.probe")).toBe(true);
    expect(screen.getByTestId("plural-one")).toHaveTextContent("1 സജീവ ഫിൽട്ടർ");
    expect(screen.getByTestId("plural-many")).toHaveTextContent("3 സജീവ ഫിൽട്ടറുകൾ");
    expect(screen.getByTestId("interp")).toHaveTextContent("ABC");
  });

  it("keeps localStorage clean on default render, persists explicit switches, and ignores invalid stored locales", async () => {
    const user = userEvent.setup();
    installTestServer({ authenticated: false });

    const { unmount } = render(
      <MemoryRouter initialEntries={["/"]}>
        <App />
      </MemoryRouter>,
    );

    expect(document.documentElement.lang).toBe("en");
    expect(document.documentElement.dir).toBe("ltr");
    expect(localStorage.length).toBe(0);

    await user.click(screen.getAllByRole("button", { name: "മലയാളം" })[0]);
    expect(document.documentElement.lang).toBe("ml");
    expect(document.documentElement.dir).toBe("ltr");
    expect(localStorage.getItem("matchmaker.locale")).toBe("ml");
    expect(
      await screen.findByRole("heading", { name: /എന്തെങ്കിലും നഷ്ടപ്പെട്ടോ/i }),
    ).toBeInTheDocument();

    unmount();

    // Reload with persisted Malayalam preference
    render(
      <MemoryRouter initialEntries={["/"]}>
        <App />
      </MemoryRouter>,
    );
    expect(document.documentElement.lang).toBe("ml");
    expect(
      await screen.findByRole("heading", { name: /എന്തെങ്കിലും നഷ്ടപ്പെട്ടോ/i }),
    ).toBeInTheDocument();

    // Switch back to English cleanly
    await user.click(screen.getAllByRole("button", { name: "English" })[0]);
    expect(document.documentElement.lang).toBe("en");
    expect(localStorage.getItem("matchmaker.locale")).toBe("en");

    // Invalid stored locale safely falls back to English
    localStorage.setItem("matchmaker.locale", "fr");
    expect(() => {
      render(
        <I18nProvider>
          <span>ok</span>
        </I18nProvider>,
      );
    }).not.toThrow();
    expect(document.documentElement.lang).toBe("en");
  }, 15000);

  it("formats dates, numbers, and bilingual descriptions cleanly across EN and ML", () => {
    expect(formatLocaleNumber(1250, "en")).toBe("1,250");
    expect(formatLocaleNumber(1250, "ml")).toMatch(/1,250|1250/);

    expect(formatLocaleCalendarDate("2026-12-15", "en")).toContain("2026");
    expect(formatLocaleCalendarDate("2026-12-15", "ml")).toContain("2026");
    expect(formatLocaleDateTime("2026-12-15T10:30:00Z", "ml").length).toBeGreaterThan(5);

    expect(localizedBiText("Leather wallet", "തുകൽ വാലറ്റ്", "en")).toBe("Leather wallet");
    expect(localizedBiText("Leather wallet", "തുകൽ വാലറ്റ്", "ml")).toBe("തുകൽ വാലറ്റ്");
    expect(localizedBiText("Leather wallet", "", "ml")).toBe("Leather wallet");
    expect(localizedBiText("", "തുകൽ വാലറ്റ്", "en")).toBe("തുകൽ വാലറ്റ്");
  });

  it("preserves unsaved Malayalam/Manglish IME search input, uploaded file, route, and exact API payloads across locale switches", async () => {
    const user = userEvent.setup();
    const { searchBodies } = installTestServer({ authenticated: true });

    render(
      <MemoryRouter initialEntries={["/search"]}>
        <App />
      </MemoryRouter>,
    );

    const locationCheckbox = await screen.findByLabelText(/Central Library Desk/i);
    await user.click(locationCheckbox);

    const combinedTab = await screen.findByRole("tab", { name: /Combined search/i });
    await user.click(combinedTab);

    const searchInput = await screen.findByLabelText(/^Description/i);
    fireEvent.compositionStart(searchInput);
    fireEvent.change(searchInput, { target: { value: "തവിട്ട് wallet" } });
    fireEvent.compositionEnd(searchInput, { data: "തവിട്ട് wallet" });

    const photoInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    expect(photoInput).not.toBeNull();
    const sampleFile = new File(["jpgdata"], "my-wallet.jpg", { type: "image/jpeg" });
    await user.upload(photoInput, sampleFile);
    expect(await screen.findByText(/my-wallet\.jpg/i)).toBeInTheDocument();

    // Toggle UI language to Malayalam and back without losing route, query, or file
    await user.click(screen.getAllByRole("button", { name: "മലയാളം" })[0]);
    expect(document.documentElement.lang).toBe("ml");
    const mlInput = await screen.findByLabelText(/^വിവരണം/i);
    expect(mlInput).toHaveValue("തവിട്ട് wallet");
    expect(screen.getByText(/my-wallet\.jpg/i)).toBeInTheDocument();

    // Remove the file and switch to Text search tab to submit clean JSON text query in ML mode vs EN mode
    await user.click(screen.getByRole("button", { name: "നീക്കം ചെയ്യുക" }));
    await user.click(screen.getByRole("tab", { name: /വിവരണ തിരയൽ/i }));
    await user.click(screen.getByRole("button", { name: "ആർക്കൈവിൽ തിരയുക" }));
    await waitFor(() => expect(searchBodies.length).toBe(1));

    await user.click(screen.getAllByRole("button", { name: "English" })[0]);
    await user.click(screen.getByRole("button", { name: "Search archive" }));
    await waitFor(() => expect(searchBodies.length).toBe(2));

    expect(searchBodies[0]).toEqual(searchBodies[1]);
    expect(searchBodies[0]).toMatchObject({ query_text: "തവിട്ട് wallet" });
  }, 20000);

  it.each([
    { route: "/", name: "Public Landing", authenticated: false },
    { route: "/login", name: "Sign In", authenticated: false },
    { route: "/account", name: "Account Settings", authenticated: true },
    { route: "/owner", name: "Owner Dashboard", authenticated: true },
    { route: "/owner/reports/new", name: "Lost Report Creation", authenticated: true },
    { route: "/owner/claims", name: "Owner Claims List", authenticated: true },
    { route: "/owner/recovery", name: "Owner Recovery History", authenticated: true },
    { route: `/staff/${ORG}`, name: "Staff Archive Overview", authenticated: true },
  ])(
    "passes axe-core WCAG accessibility checks in both EN and ML on $name ($route)",
    async ({ route, authenticated }) => {
      const user = userEvent.setup();
      installTestServer({ authenticated });

      const { container, unmount } = render(
        <MemoryRouter initialEntries={[route]}>
          <App />
        </MemoryRouter>,
      );

      // Wait for main landmark & initial data settle
      await waitFor(() => {
        expect(screen.getByRole("main")).toBeInTheDocument();
        expect(screen.queryByRole("status", { name: /Checking current session/i })).not.toBeInTheDocument();
      });
      await expectNoAxeViolations(container);

      // Switch to Malayalam via accessible switcher and re-audit
      await user.click(screen.getAllByRole("button", { name: "മലയാളം" })[0]);
      await waitFor(() => {
        expect(document.documentElement.lang).toBe("ml");
      });
      await expectNoAxeViolations(container);

      unmount();
    },
    25000,
  );
});
