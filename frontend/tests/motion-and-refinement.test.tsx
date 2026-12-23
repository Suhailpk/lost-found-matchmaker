import { readFileSync } from "node:fs";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../src/App";
import { BrandMark } from "../src/components/brand/BrandMark";
import { ArchiveStillLifeFigure } from "../src/components/brand/ArchiveStillLifeFigure";
import { ImageFallback } from "../src/components/images/ImageFallback";
import { SearchLoadingPanel } from "../src/features/search/SearchLoadingPanel";
import { LanguageSwitcher } from "../src/components";
import { I18nProvider, useI18n } from "../src/i18n";
import { MOTION_DURATION_MS } from "../src/tokens/designTokens";

const SITE_ID = "22222222-2222-4222-8222-222222222222";
const CLAIM_ID = "44444444-4444-4444-8444-444444444444";
const ITEM_ID = "55555555-5555-4555-8555-555555555555";
const PKP_ID = "66666666-6666-4666-8666-666666666666";

function jsonRes(data: unknown, status = 200) {
  return new Response(status === 204 ? null : JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function pageOf<T>(results: T[]) {
  return { count: results.length, next: null, previous: null, results };
}

function installRecoveryMock(pickupsPayload: Array<Record<string, unknown>>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    if (url.includes("/auth/me/")) {
      return jsonRes({
        user: {
          username: "owner_visual",
          email: "owner@example.test",
          first_name: "Ananya",
          last_name: "Nair",
          display_name: "Ananya Nair",
        },
        capabilities: { can_use_owner_workspace: true, organizations: [] },
      });
    }
    if (url.includes("/owner/pickups/")) {
      return jsonRes(pageOf(pickupsPayload));
    }
    if (url.includes("/owner/claims/")) {
      return jsonRes(
        pageOf([
          {
            public_id: CLAIM_ID,
            found_item: ITEM_ID,
            lost_report: null,
            status: pickupsPayload.some((p) => p.status === "completed") ? "fulfilled" : "approved",
            created_at: "2026-12-20T09:00:00Z",
            updated_at: "2026-12-23T11:00:00Z",
          },
        ]),
      );
    }
    if (url.includes("/lost-reports/") || url.includes("/categories/") || url.includes("/locations/lost/")) {
      return jsonRes(
        url.includes("/locations/lost/")
          ? pageOf([{ public_id: SITE_ID, name: "Library Desk", code: "LIB", label: "Library Desk", public_label: "Library Desk", organization: "Campus Archive" }])
          : pageOf([]),
      );
    }
    return jsonRes({}, 404);
  });
}

afterEach(() => {
  localStorage.clear();
  document.documentElement.lang = "en";
  vi.restoreAllMocks();
});

describe("Phase 5.13 — Visual Refinement, Motion Tokens, Localized Alt Text & Recovery Signature", () => {
  it("defines CSS-only calibrated motion tokens with zero undefined CSS custom properties and strict reduced-motion coverage", () => {
    const tokensCss = readFileSync("src/styles/tokens.css", "utf-8");
    const defined = new Set([...tokensCss.matchAll(/(--[a-zA-Z0-9-]+)\s*:/g)].map((m) => m[1]));

    for (const token of [
      "--duration-press",
      "--duration-hover",
      "--duration-state",
      "--duration-modal-drawer",
      "--duration-entrance",
      "--duration-recovery-success",
      "--duration-result-stagger",
    ]) {
      expect(defined.has(token), `Missing motion token ${token}`).toBe(true);
    }

    expect(MOTION_DURATION_MS.press).toBeGreaterThanOrEqual(80);
    expect(MOTION_DURATION_MS.press).toBeLessThanOrEqual(120);
    expect(MOTION_DURATION_MS.hover).toBeGreaterThanOrEqual(120);
    expect(MOTION_DURATION_MS.hover).toBeLessThanOrEqual(180);
    expect(MOTION_DURATION_MS.state).toBeGreaterThanOrEqual(150);
    expect(MOTION_DURATION_MS.state).toBeLessThanOrEqual(220);
    expect(MOTION_DURATION_MS.modalDrawer).toBeGreaterThanOrEqual(200);
    expect(MOTION_DURATION_MS.modalDrawer).toBeLessThanOrEqual(280);
    expect(MOTION_DURATION_MS.entrance).toBeGreaterThanOrEqual(250);
    expect(MOTION_DURATION_MS.entrance).toBeLessThanOrEqual(350);
    expect(MOTION_DURATION_MS.recoverySuccess).toBeGreaterThanOrEqual(350);
    expect(MOTION_DURATION_MS.recoverySuccess).toBeLessThanOrEqual(500);

    const cssFiles = [
      "src/styles/base.css",
      "src/styles/index.css",
      "src/styles/tokens.css",
      "src/styles/typography.css",
      "src/components/actions/Actions.module.css",
      "src/components/brand/BrandMark.module.css",
      "src/components/content/Content.module.css",
      "src/components/feedback/Feedback.module.css",
      "src/components/forms/Forms.module.css",
      "src/components/images/Images.module.css",
      "src/components/overlays/Overlays.module.css",
      "src/features/claims/claims.module.css",
      "src/features/owner/owner.module.css",
      "src/features/search/search.module.css",
      "src/features/staff/staff.module.css",
      "src/layouts/OwnerShell.module.css",
      "src/layouts/PublicShell.module.css",
      "src/layouts/StaffShell.module.css",
      "src/pages/AuthPages.module.css",
      "src/pages/PublicLandingPage.module.css",
    ];
    const unresolved: string[] = [];
    for (const file of cssFiles) {
      const text = readFileSync(file, "utf-8");
      for (const match of text.matchAll(/var\((--[a-zA-Z0-9-]+)/g)) {
        if (match[1] === "--result-index") continue;
        if (!defined.has(match[1])) {
          unresolved.push(`${file}:${match[1]}`);
        }
      }
    }
    expect(unresolved).toEqual([]);

    for (const animatedCss of [
      "src/styles/base.css",
      "src/styles/tokens.css",
      "src/pages/PublicLandingPage.module.css",
      "src/components/overlays/Overlays.module.css",
      "src/components/feedback/Feedback.module.css",
      "src/components/content/Content.module.css",
      "src/features/search/search.module.css",
      "src/features/claims/claims.module.css",
    ]) {
      expect(readFileSync(animatedCss, "utf-8")).toContain("@media (prefers-reduced-motion: reduce)");
    }
  });

  it("localizes landing illustration, icon-only BrandMark, and ImageFallback alternative text between EN and ML", async () => {
    const user = userEvent.setup();

    function LocaleToggleButton() {
      const { setLocale } = useI18n();
      return (
        <button type="button" onClick={() => setLocale("ml")}>
          Switch ML
        </button>
      );
    }

    const { container } = render(
      <I18nProvider>
        <LocaleToggleButton />
        <LanguageSwitcher />
        <ArchiveStillLifeFigure />
        <BrandMark iconOnly />
        <ImageFallback />
      </I18nProvider>,
    );

    expect(
      screen.getByRole("img", { name: /Original editorial archival still-life illustration/i }),
    ).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Lost & Found Matchmaker" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Sanitized photo pending or omitted" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Switch ML" }));

    expect(
      screen.getByRole("img", { name: /ആർക്കൈവ് സ്റ്റിൽ-ലൈഫ് ചിത്രീകരണം/i }),
    ).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "ലോസ്റ്റ് & ഫൗണ്ട് മാച്ച്മേക്കർ" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "പരിശോധിച്ച ഫോട്ടോ ലഭ്യമല്ല" })).toBeInTheDocument();

    const results = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(results.violations).toEqual([]);
  });

  it("renders the signature 'Together again.' confirmation panel only when a completed recovery is confirmed by the backend, and works in EN and ML", async () => {
    const user = userEvent.setup();

    // 1. Scheduled pickup only -> never display "Together again." prematurely
    installRecoveryMock([
      {
        public_id: PKP_ID,
        claim: CLAIM_ID,
        location: SITE_ID,
        status: "scheduled",
        scheduled_for: "2026-12-28T11:00:00Z",
        completed_at: null,
      },
    ]);

    const first = render(
      <MemoryRouter initialEntries={["/owner/recovery"]}>
        <App />
      </MemoryRouter>,
    );
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1, name: "Pickups & recovery history" })).toBeInTheDocument();
    });
    expect(screen.queryByRole("heading", { name: /Together again\./i })).not.toBeInTheDocument();
    first.unmount();

    // 2. Backend returns status="completed" -> renders signature recovery panel cleanly in EN & ML
    installRecoveryMock([
      {
        public_id: PKP_ID,
        claim: CLAIM_ID,
        location: SITE_ID,
        status: "completed",
        scheduled_for: "2026-12-23T10:00:00Z",
        completed_at: "2026-12-23T11:15:00Z",
      },
    ]);

    const { container } = render(
      <MemoryRouter initialEntries={["/owner/recovery"]}>
        <App />
      </MemoryRouter>,
    );

    expect(await screen.findByRole("heading", { name: "Together again." })).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: "മലയാളം" })[0]);
    expect(await screen.findByRole("heading", { name: "വീണ്ടും ഒത്തുചേർന്നു." })).toBeInTheDocument();

    const results = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(results.violations).toEqual([]);
  }, 20000);

  it("exposes genuine indeterminate SearchLoadingPanel cancellation without invented percentages", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();

    render(
      <I18nProvider>
        <SearchLoadingPanel mode="combined" scopeSummary="Library Desk" onCancel={onCancel} />
      </I18nProvider>,
    );

    expect(screen.queryByText(/%/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancel search" }));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});
