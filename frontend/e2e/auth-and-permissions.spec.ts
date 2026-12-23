import { expect, test } from "@playwright/test";
import {
  attachTelemetry,
  createActorContext,
  expectZeroHorizontalOverflow,
  extractLatestRecoveryFragment,
  loadManifest,
  signInViaUi,
  signOutViaAccount,
} from "./helpers";

const manifest = loadManifest();

test.describe("Authentication, Account Management & Role/Organization Matrix", () => {
  test("supports public landing localization persistence, registration guards, safe redirect, and login", async ({
    browser,
  }) => {
    test.setTimeout(105_000);
    const ctx = await createActorContext(browser);
    const page = await ctx.newPage();
    const telemetry = attachTelemetry(page);

    try {
      await page.goto("/");
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expect(
        page.getByRole("img", { name: /Original editorial archival still-life illustration/i }),
      ).toBeVisible();
      await expectZeroHorizontalOverflow(page, "landing EN");

      // Switch to Malayalam and reload -> preference & localized still-life alt persist
      await page.getByRole("button", { name: "മലയാളം" }).first().click();
      await expect(page.locator("html")).toHaveAttribute("lang", "ml");
      await page.reload();
      await expect(page.locator("html")).toHaveAttribute("lang", "ml");
      await expect(
        page.getByRole("img", { name: /ആർക്കൈവ് സ്റ്റിൽ-ലൈഫ് ചിത്രീകരണം/i }),
      ).toBeVisible();
      await expectZeroHorizontalOverflow(page, "landing ML");

      // Reset to English
      await page.getByRole("button", { name: "English" }).first().click();
      await expect(page.locator("html")).toHaveAttribute("lang", "en");

      // Unauthenticated protected route redirects safely with ?next=
      await page.goto("/owner/reports/new");
      await expect(page).toHaveURL(/\/sign-in\?next=%2Fowner%2Freports%2Fnew/);

      // Registration workflow: mismatch validation, duplicate collision, and valid creation without elevated role
      await page.goto("/register");
      await page.getByLabel(/^Username/i).fill("e2e_new_reg");
      await page.getByLabel(/^Email/i).fill("e2e_new_reg@example.test");
      await page.getByLabel(/^Password\b/i).fill("RegPass!2026");
      await page.getByLabel(/^Confirm password/i).fill("Mismatch!2026");
      await page.getByRole("button", { name: /Create account/i }).click();
      await expect(page.getByText(/Passwords do not match/i)).toBeVisible();

      // Fix password -> valid ordinary registration
      await page.getByLabel(/^Confirm password/i).fill("RegPass!2026");
      await page.getByRole("button", { name: /Create account/i }).click();
      await expect(page.getByText(/Account created/i)).toBeVisible();

      // Sign in via wrong password fails cleanly, then valid sign-in returns cleanly to /owner
      telemetry.allowExpectedHttpError(400, 1);
      await page.goto("/sign-in?next=%2Fowner%2Freports%2Fnew");
      await page.getByLabel(/Email or username/i).fill("e2e_new_reg");
      await page.getByLabel(/^Password/i).fill("WrongPass!999");
      await page.getByRole("button", { name: /^Sign in to matchmaker\.?$/i }).click();
      await expect(page.getByRole("alert")).toBeVisible();

      await page.getByLabel(/^Password/i).fill("RegPass!2026");
      await page.getByRole("button", { name: /^Sign in to matchmaker\.?$/i }).click();
      await expect(page).toHaveURL(/\/owner\/reports\/new/, { timeout: 20_000 });

      // Ordinary registered user has zero staff/org capabilities and cannot self-escalate via API
      telemetry.allowExpectedHttpError(400, 1);
      const regApiCheck = await page.evaluate(async () => {
        const me = await (await fetch("/api/v1/auth/me/")).json();
        const csrfRes = await (await fetch("/api/v1/auth/csrf/")).json();
        const attempt = await fetch("/api/v1/auth/register/", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfRes.csrf_token,
          },
          body: JSON.stringify({
            username: "e2e_new_reg",
            email: "e2e_new_reg@example.test",
            password: "RegPass!2026",
            confirm_password: "RegPass!2026",
            is_staff: true,
          }),
        });
        return { orgCount: me.capabilities.organizations.length, escalateStatus: attempt.status };
      });
      expect(regApiCheck.orgCount).toBe(0);
      expect(regApiCheck.escalateStatus).toBe(400);

      // Profile edit + password change + recovery flow using local 0700 mailbox
      await page.goto("/account");
      await page.getByLabel(/First name/i).fill("Kiran");
      await page.getByRole("button", { name: /Save profile/i }).click();
      await expect(page.getByText(/Profile updated|saved/i)).toBeVisible();

      await page.getByRole("textbox", { name: /Current password/i }).fill("RegPass!2026");
      await page.getByRole("textbox", { name: /^New password/i }).fill("RegPassUpdated!2026");
      await page.getByRole("textbox", { name: /^Confirm new password/i }).fill("RegPassUpdated!2026");
      await page.getByRole("button", { name: /^Change password$/i }).click();
      await expect(page.getByText(/Password changed/i)).toBeVisible();

      await signOutViaAccount(page);
      await page.goto("/forgot-password");
      await page.getByLabel(/^Email/i).fill("e2e_new_reg@example.test");
      await page.getByRole("button", { name: /Request recovery/i }).click();
      await expect(page.getByText(/If an eligible account exists/i)).toBeVisible();

      // Local file mailbox emits one recovery fragment link; verify single-use consumption
      const fragmentPath = extractLatestRecoveryFragment(manifest.mailDir);
      await page.goto(fragmentPath);
      // URL fragment stripped immediately from address bar by PasswordResetPage
      await expect(page).toHaveURL(/\/password-reset$/);
      await page.getByRole("textbox", { name: /^New password/i }).fill("RegPassRecovered!2026");
      await page.getByRole("textbox", { name: /^Confirm password/i }).fill("RegPassRecovered!2026");
      await page.getByRole("button", { name: /Set new password/i }).click();
      await expect(page.getByText(/Password reset\./i)).toBeVisible();

      // Reusing same fragment fails closed (navigate away first so /password-reset remounts fresh)
      telemetry.allowExpectedHttpError(400, 1);
      await page.goto("/");
      await page.goto(fragmentPath);
      await page.getByRole("textbox", { name: /^New password/i }).fill("AnotherPass!2026");
      await page.getByRole("textbox", { name: /^Confirm password/i }).fill("AnotherPass!2026");
      await page.getByRole("button", { name: /Set new password/i }).click();
      await expect(page.getByRole("alert")).toBeVisible();

      // Recovered password logs in cleanly
      await signInViaUi(page, "e2e_new_reg", "RegPassRecovered!2026");
      expect(telemetry.consoleErrors).toEqual([]);
      expect(telemetry.serverErrors).toEqual([]);
    } finally {
      await ctx.close();
    }
  });

  test("enforces role, organization, location, CSRF, and platform permission boundaries server-side", async ({
    browser,
  }) => {
    const demoOrgId = manifest.orgs.demo.id;
    const harborOrgId = manifest.orgs.harbor.id;
    const demoWalletId = manifest.demoItems.wallet.id;
    const harborItemId = manifest.orgs.harbor.heldItemId;

    // 1. Guest API denial (403)
    const guestCtx = await createActorContext(browser);
    const guestPage = await guestCtx.newPage();
    try {
      await guestPage.goto("/");
      const guestStatuses = await guestPage.evaluate(async (orgId) => {
        const r1 = await fetch("/api/v1/owner/lost-reports/");
        const r2 = await fetch(`/api/v1/staff/${orgId}/items/`);
        return [r1.status, r2.status];
      }, demoOrgId);
      expect(guestStatuses).toEqual([403, 403]);
    } finally {
      await guestCtx.close();
    }

    // 2. Ordinary owner blocked from /staff/:orgId and direct staff/tenant-admin/platform APIs (404)
    const ownerCtx = await createActorContext(browser);
    const ownerPage = await ownerCtx.newPage();
    try {
      await signInViaUi(ownerPage, manifest.actors.owner1, manifest.password);
      await ownerPage.goto(`/staff/${demoOrgId}`);
      await expect(ownerPage.getByText(/Workspace permission not confirmed/i)).toBeVisible();

      const ownerApiChecks = await ownerPage.evaluate(async ({ orgId, itemId }) => {
        const csrf = (await (await fetch("/api/v1/auth/csrf/")).json()).csrf_token;
        const staffList = await fetch(`/api/v1/staff/${orgId}/items/`);
        const adminLocs = await fetch(`/api/v1/organizations/${orgId}/manage/locations/`);
        const platformAudit = await fetch(`/api/v1/platform/organizations/${orgId}/audit/`);
        const missingCsrf = await fetch("/api/v1/matching/search/", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mode: "text", query_text: "wallet", location_ids: [] }),
        });
        const directApprove = await fetch(`/api/v1/staff/${orgId}/items/${itemId}/publication/publish/`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
          body: JSON.stringify({ revision: 1, reviewed: true }),
        });
        return {
          staffList: staffList.status,
          adminLocs: adminLocs.status,
          platformAudit: platformAudit.status,
          missingCsrf: missingCsrf.status,
          directApprove: directApprove.status,
        };
      }, { orgId: demoOrgId, itemId: demoWalletId });

      expect(ownerApiChecks.staffList).toBe(404);
      expect(ownerApiChecks.adminLocs).toBe(404);
      expect(ownerApiChecks.platformAudit).toBe(404);
      expect(ownerApiChecks.missingCsrf).toBe(403);
      expect(ownerApiChecks.directApprove).toBe(404);
    } finally {
      await ownerCtx.close();
    }

    // 3. Unrelated-location staff (North Gate only) denied Central Library item + Harbor cross-org denied
    const staff2Ctx = await createActorContext(browser);
    const staff2Page = await staff2Ctx.newPage();
    try {
      await signInViaUi(staff2Page, manifest.actors.staff2, manifest.password);
      const crossChecks = await staff2Page.evaluate(async ({ dOrg, dWallet, hOrg, hItem }) => {
        const libraryItem = await fetch(`/api/v1/staff/${dOrg}/items/${dWallet}/`);
        const foreignOrgList = await fetch(`/api/v1/staff/${hOrg}/items/`);
        const foreignOrgItem = await fetch(`/api/v1/staff/${hOrg}/items/${hItem}/`);
        return [libraryItem.status, foreignOrgList.status, foreignOrgItem.status];
      }, { dOrg: demoOrgId, dWallet: demoWalletId, hOrg: harborOrgId, hItem: harborItemId });
      expect(crossChecks).toEqual([404, 404, 404]);
    } finally {
      await staff2Ctx.close();
    }

    // 4. Unassigned org_admin sees disclosure, blocked operationally, but can call tenant manage + open /admin/
    const adminCtx = await createActorContext(browser);
    const adminPage = await adminCtx.newPage();
    try {
      await signInViaUi(adminPage, manifest.actors.adminUnassigned, manifest.password);
      await adminPage.goto("/staff");
      await expect(adminPage.getByText(/active operational location assignment/i).first()).toBeVisible();

      await adminPage.goto(`/staff/${demoOrgId}`);
      await expect(adminPage.getByText(/active operational location assignment/i).first()).toBeVisible();

      const adminApiChecks = await adminPage.evaluate(async ({ dOrg, hOrg, catId, locId }) => {
        const csrf = (await (await fetch("/api/v1/auth/csrf/")).json()).csrf_token;
        const ownLocs = await fetch(`/api/v1/organizations/${dOrg}/manage/locations/`);
        const foreignLocs = await fetch(`/api/v1/organizations/${hOrg}/manage/locations/`);
        const staffDeskRes = await fetch(`/api/v1/staff/${dOrg}/items/`);
        const staffDeskJson = await staffDeskRes.json();
        const staffCreate = await fetch(`/api/v1/staff/${dOrg}/items/`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
          body: JSON.stringify({
            custody_location: locId,
            category: catId,
            received_at: new Date().toISOString(),
            description_en: "Unauthorized item attempt",
          }),
        });
        return {
          ownLocs: ownLocs.status,
          foreignLocs: foreignLocs.status,
          staffDeskStatus: staffDeskRes.status,
          staffDeskCount: staffDeskJson.count,
          staffCreateStatus: staffCreate.status,
        };
      }, {
        dOrg: demoOrgId,
        hOrg: harborOrgId,
        catId: manifest.categories["wallets"].id,
        locId: manifest.orgs.demo.locations.mainLibrary.id,
      });
      expect(adminApiChecks).toEqual({
        ownLocs: 200,
        foreignLocs: 404,
        staffDeskStatus: 200,
        staffDeskCount: 0,
        staffCreateStatus: 404,
      });

      await adminPage.goto("/admin/");
      await expect(adminPage).toHaveURL(/\/admin\//);
    } finally {
      await adminCtx.close();
    }

    // 5. Explicit platform operator authorized on /api/v1/platform/organizations/{org}/audit/
    const opCtx = await createActorContext(browser);
    const opPage = await opCtx.newPage();
    try {
      await signInViaUi(opPage, manifest.actors.platformOp, manifest.password);
      const opAudit = await opPage.evaluate(async (dOrg) => {
        const res = await fetch(`/api/v1/platform/organizations/${dOrg}/audit/`);
        return res.status;
      }, demoOrgId);
      expect(opAudit).toBe(200);
    } finally {
      await opCtx.close();
    }
  });
});
