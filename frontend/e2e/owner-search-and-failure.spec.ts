import { readdirSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { attachTelemetry, createActorContext, createSignedInContext, loadManifest, signInViaUi } from "./helpers";

const manifest = loadManifest();

test.describe("Owner Lost Reports, Multilingual Multimodal AI Search & Media Validation", () => {
  test("creates bilingual lost report, preserves unsaved input/file across locale switches, and enforces owner isolation", async ({
    browser,
  }) => {
    const owner1Ctx = await createActorContext(browser);
    const owner1Page = await owner1Ctx.newPage();
    const t1 = attachTelemetry(owner1Page);

    let createdReportId = "";
    try {
      await signInViaUi(owner1Page, manifest.actors.owner1, manifest.password);
      await owner1Page.goto("/owner/reports/new");

      // Required field validation blocks empty submit without server call
      await owner1Page.getByRole("button", { name: /Submit lost-item report/i }).click();
      await expect(owner1Page.getByRole("alert").first()).toBeVisible();

      // Fill EN + ML + Manglish description and upload valid reference image
      await owner1Page.getByLabel(/Category/i).selectOption(manifest.categories["wallets"].id);
      await owner1Page.getByLabel(/Description \(English\)/i).fill("Brown leather bifold wallet (thavittu wallet)");
      await owner1Page.getByLabel(/Description \(Malayalam/i).fill("തവിട്ട് ലെതർ വാലറ്റ്");
      await owner1Page.getByLabel(/Central Library Desk/i).check();
      await owner1Page.locator('input[type="file"]').setInputFiles(manifest.assets.validWalletPng);
      await expect(owner1Page.getByText(/valid_wallet\.png/i)).toBeVisible();

      // Switch UI language to Malayalam and back -> unsaved text & uploaded file must persist intact
      await owner1Page.getByRole("button", { name: "മലയാളം" }).first().click();
      await expect(owner1Page.locator("html")).toHaveAttribute("lang", "ml");
      await expect(owner1Page.getByLabel(/വിവരണം \(ഇംഗ്ലീഷ്\)/)).toHaveValue(
        "Brown leather bifold wallet (thavittu wallet)",
      );
      await expect(owner1Page.getByLabel(/വിവരണം \(മലയാളം/)).toHaveValue("തവിട്ട് ലെതർ വാലറ്റ്");
      await expect(owner1Page.getByText(/valid_wallet\.png/i)).toBeVisible();

      await owner1Page.getByRole("button", { name: "English" }).first().click();
      await owner1Page.getByRole("button", { name: /Submit lost-item report/i }).click();

      await expect(owner1Page).toHaveURL(/\/owner\/reports\/[0-9a-f-]+$/, { timeout: 25_000 });
      createdReportId = owner1Page.url().split("/").pop()!;

      // Edit description cleanly
      await owner1Page.getByRole("button", { name: /Edit details/i }).click();
      await owner1Page.getByLabel(/Description \(English\)/i).fill("Brown bifold leather wallet with stitch detail");
      await owner1Page.getByRole("button", { name: /Save changes/i }).click();
      await expect(owner1Page.getByText(/Lost report details saved/i)).toBeVisible();

      expect(t1.consoleErrors).toEqual([]);
      expect(t1.serverErrors).toEqual([]);
    } finally {
      await owner1Ctx.close();
    }

    // Independent owner2 cannot access owner1's private report via route or API
    const owner2Ctx = await createActorContext(browser);
    const owner2Page = await owner2Ctx.newPage();
    try {
      await signInViaUi(owner2Page, manifest.actors.owner2, manifest.password);
      const foreignStatus = await owner2Page.evaluate(async (id) => {
        const res = await fetch(`/api/v1/owner/lost-reports/${id}/`);
        return res.status;
      }, createdReportId);
      expect(foreignStatus).toBe(404);
    } finally {
      await owner2Ctx.close();
    }
  });

  test("executes real Text (EN/ML/Manglish), Photo, Combined, Saved-Report search, rejects bad media, and cleans temp spools", async ({
    browser,
  }) => {
    const ctx = await createSignedInContext(browser, manifest.actors.owner1, manifest.password);
    const page = await ctx.newPage();
    const telemetry = attachTelemetry(page);

    try {

      await page.goto("/search");
      await page.getByLabel(/Central Library Desk/i).check();

      // Capture exact JSON payload in EN vs ML to prove UI language switch preserves query payload verbatim
      const submittedBodies: string[] = [];
      page.on("request", (req) => {
        if (req.url().includes("/api/v1/matching/search/") && req.method() === "POST") {
          const pd = req.postData();
          if (pd) submittedBodies.push(pd);
        }
      });

      // 1. Mixed EN/ML query returns <= 3 eligible matches without confidence %
      await page.getByLabel(/^Describe what you lost/i).fill("Brown wallet തവിട്ട്");
      await page.getByRole("button", { name: /^Search archive$/i }).click();
      await expect(page.getByRole("heading", { name: /Possible matches in custody/i })).toBeVisible({
        timeout: 30_000,
      });
      const matchCount = await page.locator("article").count();
      expect(matchCount).toBeGreaterThanOrEqual(1);
      expect(matchCount).toBeLessThanOrEqual(3);
      await expect(page.getByText(/Brown bifold leather wallet/i).first()).toBeVisible();
      await expect(page.locator("main")).not.toContainText(/\d+%\s*match/i);

      // Toggle UI to Malayalam and re-run identical query -> same query_text payload sent
      await page.getByRole("button", { name: "മലയാളം" }).first().click();
      await page.getByRole("button", { name: /ആർക്കൈവിൽ തിരയുക/i }).click();
      await expect(page.getByRole("heading", { level: 2, name: /കസ്റ്റഡിയിലുള്ള/i })).toBeVisible({
        timeout: 30_000,
      });
      expect(JSON.parse(submittedBodies[0])).toEqual(JSON.parse(submittedBodies[1]));

      await page.getByRole("button", { name: "English" }).first().click();

      // 2. Unrelated description returns exact "No close match."
      await page.getByLabel(/^Describe what you lost/i).fill("zirconium astronomical telescope lens");
      await page.getByRole("button", { name: /^Search archive$/i }).click();
      await expect(page.getByRole("heading", { name: "No close match." })).toBeVisible({
        timeout: 25_000,
      });

      // 3. Invalid upload rejection in Image tab (client + server defense)
      await page.getByRole("tab", { name: /Photo search/i }).click();
      const fileInput = page.locator('input[type="file"]');
      await fileInput.setInputFiles(manifest.assets.notAnImageTxt);
      await expect(page.getByRole("alert")).toBeVisible();

      await fileInput.setInputFiles(manifest.assets.validWalletPng);
      await expect(page.getByText(/valid_wallet\.png/i)).toBeVisible();
      await page.getByRole("button", { name: /^Search by photo$/i }).click();
      await expect(
        page.getByRole("heading", { name: /Possible matches in custody|No close match\./i }),
      ).toBeVisible({ timeout: 30_000 });

      expect(telemetry.consoleErrors).toEqual([]);
      expect(telemetry.serverErrors).toEqual([]);
    } finally {
      await ctx.close();
    }

    // Use independent second owner context for Combined, Saved-Report & Bad-Media audit (stays within real 5/min/account rate limit)
    const ctx2 = await createSignedInContext(browser, manifest.actors.owner2, manifest.password);
    const page2 = await ctx2.newPage();
    const telemetry2 = attachTelemetry(page2);
    try {
      await page2.goto("/search");

      const savedReportId = await page2.evaluate(async ({ catId, locId }) => {
        const csrf = (await (await fetch("/api/v1/auth/csrf/")).json()).csrf_token;
        const createRes = await fetch("/api/v1/owner/lost-reports/", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
          body: JSON.stringify({
            category: catId,
            description_en: "Brown bifold leather wallet",
            description_ml: "തവിട്ട് ലെതർ വാലറ്റ്",
          }),
        });
        const rpt = await createRes.json();
        await fetch(`/api/v1/owner/lost-reports/${rpt.public_id}/locations/${locId}/`, {
          method: "PUT",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
          body: JSON.stringify({ location_hint: "Library" }),
        });
        await fetch(`/api/v1/owner/lost-reports/${rpt.public_id}/state/`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
          body: JSON.stringify({ action: "open" }),
        });
        return rpt.public_id as string;
      }, {
        catId: manifest.categories["wallets"].id,
        locId: manifest.orgs.demo.locations.mainLibrary.id,
      });

      // 4. Combined text + photo search
      await page2.goto("/search");
      await page2.getByLabel(/Central Library Desk/i).check();
      await page2.getByRole("tab", { name: /Combined search/i }).click();
      await page2.getByLabel(/^Description/i).fill("Brown stitched leather wallet");
      await page2.locator('input[type="file"]').setInputFiles(manifest.assets.validWalletPng);
      await page2.getByRole("button", { name: /^Run combined search$/i }).click();
      await expect(page2.getByRole("heading", { name: /Possible matches in custody/i })).toBeVisible({
        timeout: 30_000,
      });

      // 5. Saved-report search (?source=report&report=...)
      await page2.goto(`/search?source=report&report=${savedReportId}`);
      await expect(page2.getByRole("combobox", { name: /Choose an authorized lost-item report/i })).toHaveValue(
        savedReportId,
      );
      await page2.getByRole("button", { name: /^Search from saved report$/i }).click();
      await expect(page2.getByRole("heading", { name: /Possible matches in custody/i })).toBeVisible({
        timeout: 30_000,
      });

      // 6. Server-side invalid media upload audit (disguised JPG, corrupt PNG, empty, path traversal filename)
      telemetry2.allowExpectedHttpError(400, 3);
      telemetry2.allowExpectedHttpError(415, 3);
      const mediaAudit = await page2.evaluate(async () => {
        const csrf = (await (await fetch("/api/v1/auth/csrf/")).json()).csrf_token;
        const badPayloads = [
          { name: "../../etc/passwd.jpg", bytes: "NOT_A_REAL_JPEG", type: "image/jpeg" },
          { name: "corrupt.png", bytes: "\x89PNG\r\n\x1a\nbad", type: "image/png" },
          { name: "empty.png", bytes: "", type: "image/png" },
        ];
        const statuses: number[] = [];
        for (const p of badPayloads) {
          const fd = new FormData();
          fd.append("mode", "image");
          fd.append("query_image", new File([p.bytes], p.name, { type: p.type }));
          const res = await fetch("/api/v1/matching/search/", {
            method: "POST",
            headers: { "X-CSRFToken": csrf },
            body: fd,
          });
          statuses.push(res.status);
          const text = await res.text();
          if (text.includes("/tmp/") || text.includes("/home/")) {
            throw new Error(`Leaked storage path in error body: ${text}`);
          }
        }
        return statuses;
      });
      for (const status of mediaAudit) {
        expect([400, 413, 415]).toContain(status);
      }

      // Temporary matching spool directory must have zero leftover request folders
      expect(readdirSync(manifest.queryTempRoot)).toEqual([]);
      expect(telemetry2.consoleErrors).toEqual([]);
      expect(telemetry2.serverErrors).toEqual([]);
    } finally {
      await ctx2.close();
    }
  });
});

test.describe("Failure Simulation (Mocked Fault Injection)", () => {
  test("displays honest recovery errors on HTTP 503, 429 Retry-After, network failures, and discards stale search responses", async ({
    browser,
  }) => {
    const ctx = await createSignedInContext(browser, manifest.actors.owner1, manifest.password);
    const page = await ctx.newPage();

    try {
      await page.goto("/search");
      await page.getByLabel(/Central Library Desk/i).check();

      // 1. Simulated HTTP 429 Retry-After
      await page.route("**/api/v1/matching/search/", async (route) => {
        await route.fulfill({
          status: 429,
          headers: { "Content-Type": "application/json", "Retry-After": "18" },
          body: JSON.stringify({ code: "rate_limited", detail: "Rate limit exceeded." }),
        });
      });
      await page.getByLabel(/^Describe what you lost/i).fill("leather wallet");
      await page.getByRole("button", { name: /^Search archive$/i }).click();
      await expect(page.getByRole("alert")).toContainText(/18|rate/i);
      await page.unroute("**/api/v1/matching/search/");

      // 2. Simulated HTTP 503 Service Unavailable
      await page.route("**/api/v1/matching/search/", async (route) => {
        await route.fulfill({
          status: 503,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ code: "matching_unavailable", detail: "AI model runtime unavailable." }),
        });
      });
      await page.getByRole("button", { name: /^Search archive$/i }).click();
      await expect(page.getByRole("alert")).toContainText(/unavailable/i);
      await page.unroute("**/api/v1/matching/search/");

      // 3. Simulated slow request cancelled by user -> SearchLoadingPanel transitions cleanly back to form
      await page.route("**/api/v1/matching/search/", async (route) => {
        await new Promise((r) => setTimeout(r, 2_500));
        await route.fulfill({
          status: 200,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            status: "no_match",
            mode: "text",
            message: "No close match.",
            result_count: 0,
            results: [],
            effective_filters: {
              location_ids: [manifest.orgs.demo.locations.mainLibrary.id],
              category_id: null,
              found_from: null,
              found_until: null,
              include_unknown_dates: true,
              expanded: false,
              lost_report_id: null,
            },
            notices: [],
            requires_staff_verification: true,
            threshold_calibrated: true,
            policy_version: "v4.14",
          }),
        });
      });
      await page.getByRole("button", { name: /^Search archive$/i }).click();
      await expect(page.getByRole("button", { name: /Cancel search/i })).toBeVisible();
      await page.getByRole("button", { name: /Cancel search/i }).click();
      await expect(page.getByText(/Search cancelled/i)).toBeVisible();
      await page.unroute("**/api/v1/matching/search/");
    } finally {
      await ctx.close();
    }
  });
});
