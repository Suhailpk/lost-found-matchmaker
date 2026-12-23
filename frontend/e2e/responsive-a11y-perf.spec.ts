import { expect, test } from "@playwright/test";
import {
  attachTelemetry,
  createActorContext,
  expectZeroHorizontalOverflow,
  loadManifest,
  runAxeScan,
  signInViaUi,
} from "./helpers";

const manifest = loadManifest();

const VIEWPORT_WIDTHS = [
  { width: 320, height: 720 },
  { width: 375, height: 812 },
  { width: 390, height: 844 },
  { width: 768, height: 1024 },
  { width: 1024, height: 768 },
  { width: 1280, height: 800 },
  { width: 1440, height: 900 },
] as const;

test.describe("Responsive Reflow, EN/ML Accessibility (axe-core), Reduced Motion & Performance Telemetry", () => {
  test("passes 7-width EN/ML responsive reflow, axe-core scans, Web Storage privacy checks, and lab timings", async ({
    browser,
  }) => {
    const demoOrgId = manifest.orgs.demo.id;
    const ctx = await createActorContext(browser);
    const page = await ctx.newPage();
    const telemetry = attachTelemetry(page);

    try {
      // Cold landing timing & CLS measurement
      const coldStart = Date.now();
      await page.goto("/");
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      const coldMs = Date.now() - coldStart;
      expect(coldMs).toBeLessThan(15_000);

      const perfMetrics = await page.evaluate(() => {
        const nav = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined;
        return {
          domInteractiveMs: nav ? Math.round(nav.domInteractive) : null,
          loadEventMs: nav ? Math.round(nav.loadEventEnd) : null,
          localStorageKeys: Object.keys(localStorage),
          sessionStorageKeys: Object.keys(sessionStorage),
        };
      });
      // Default EN landing keeps Web Storage empty
      expect(perfMetrics.localStorageKeys).toEqual([]);
      expect(perfMetrics.sessionStorageKeys).toEqual([]);

      // Multi-width EN + ML sweep on Landing
      for (const vp of VIEWPORT_WIDTHS) {
        await page.setViewportSize(vp);
        await expectZeroHorizontalOverflow(page, `/ EN @ ${vp.width}`);
      }
      await page.getByRole("button", { name: "മലയാളം" }).first().click();
      for (const vp of VIEWPORT_WIDTHS) {
        await page.setViewportSize(vp);
        await expectZeroHorizontalOverflow(page, `/ ML @ ${vp.width}`);
      }
      await page.getByRole("button", { name: "English" }).first().click();
      await page.setViewportSize({ width: 1280, height: 800 });

      // Guest axe-core audits
      await runAxeScan(page, "/ EN");
      await page.goto("/sign-in");
      await runAxeScan(page, "/sign-in EN");

      // Protected routes multi-width & axe-core in EN + ML
      await signInViaUi(page, manifest.actors.staff1, manifest.password);
      for (const route of ["/owner", "/owner/reports/new", "/search", "/owner/claims", "/owner/recovery", `/staff/${demoOrgId}`]) {
        await page.setViewportSize({ width: 1280, height: 800 });
        await page.goto(route);
        await expect(page.getByRole("main")).toBeVisible();
        await expectZeroHorizontalOverflow(page, `${route} EN @ 1280`);
        await runAxeScan(page, `${route} EN`);

        await page.setViewportSize({ width: 320, height: 720 });
        await expectZeroHorizontalOverflow(page, `${route} EN @ 320`);

        await page.setViewportSize({ width: 1280, height: 800 });
        await page.getByRole("button", { name: "മലയാളം" }).first().click();
        await expect(page.locator("html")).toHaveAttribute("lang", "ml");
        if (route === `/staff/${demoOrgId}`) {
          await expect(page.getByText("ചുമതലപ്പെടുത്തിയ സ്റ്റാഫ്").first()).toBeVisible();
        }
        await expectZeroHorizontalOverflow(page, `${route} ML @ 1280`);
        await runAxeScan(page, `${route} ML`);

        await page.setViewportSize({ width: 320, height: 720 });
        await expectZeroHorizontalOverflow(page, `${route} ML @ 320`);

        await page.setViewportSize({ width: 1280, height: 800 });
        await page.getByRole("button", { name: "English" }).first().click();
      }

      // Only optional coarse UI locale is ever written to localStorage; never tokens/queries/passwords
      const storageAfterSweep = await page.evaluate(() => ({
        ls: { ...localStorage },
        ss: { ...sessionStorage },
      }));
      expect(Object.keys(storageAfterSweep.ss)).toEqual([]);
      expect(Object.keys(storageAfterSweep.ls)).toEqual(["matchmaker.locale"]);

      expect(telemetry.consoleErrors).toEqual([]);
      expect(telemetry.serverErrors).toEqual([]);
    } finally {
      await ctx.close();
    }
  });

  test("honors prefers-reduced-motion: reduce across Chromium contexts", async ({ browser }) => {
    const reducedCtx = await createActorContext(browser, { reducedMotion: "reduce" });
    const page = await reducedCtx.newPage();
    try {
      await page.goto("/");
      const reducedCheck = await page.evaluate(() => {
        const hero = document.querySelector('section[aria-labelledby="hero-heading"]');
        return {
          matches: window.matchMedia("(prefers-reduced-motion: reduce)").matches,
          heroAnim: hero ? getComputedStyle(hero).animationName : null,
          heroDur: hero ? getComputedStyle(hero).animationDuration : null,
        };
      });
      expect(reducedCheck.matches).toBe(true);
      expect(reducedCheck.heroAnim).toBe("none");
      expect(reducedCheck.heroDur).toBe("0s");
    } finally {
      await reducedCtx.close();
    }
  });
});
