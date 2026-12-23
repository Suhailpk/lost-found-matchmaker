import { execFileSync } from "node:child_process";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { attachTelemetry, createActorContext, createSignedInContext, loadManifest, signInViaUi } from "./helpers";

const manifest = loadManifest();

test.describe("Genuine Staff Inventory Lifecycle, Publication, Claims, Handover & Recovery", () => {
  test("executes staff intake, EXIF photo moderation, held custody transfer, ordinary publication, embedding refresh, and live search discovery", async ({
    browser,
  }) => {
    const staffCtx = await createActorContext(browser);
    const staffPage = await staffCtx.newPage();
    const sTelemetry = attachTelemetry(staffPage);

    const demoOrgId = manifest.orgs.demo.id;
    let intakeItemId = "";
    try {
      await signInViaUi(staffPage, manifest.actors.staff1, manifest.password);
      await staffPage.goto(`/staff/${demoOrgId}/inventory/new`);

      await staffPage.getByLabel(/^Category/i).selectOption(manifest.categories["bottles"].id);
      await staffPage.getByLabel(/English description/i).fill("Forest-green insulated steel bottle with loop cap");
      await staffPage.getByLabel(/Malayalam \/ Manglish description/i).fill("പച്ച നിറമുള്ള സ്റ്റീൽ വാട്ടർ ബോട്ടിൽ");
      await staffPage.getByLabel(/Current custody location/i).selectOption(manifest.orgs.demo.locations.northGate.id);
      await staffPage.getByLabel(/Serial number/i).fill("SER-BOTTLE-992");
      await staffPage.getByLabel(/Verification notes/i).fill("Small dent near base rim (private only)");
      await staffPage.getByRole("button", { name: /Register held item/i }).click();

      await expect(staffPage.getByText(/Receipt recorded/i)).toBeVisible({ timeout: 20_000 });
      await staffPage.getByRole("link", { name: /Open held item/i }).click();
      await expect(staffPage).toHaveURL(new RegExp(`/staff/${demoOrgId}/inventory/[0-9a-f-]+`));
      intakeItemId = staffPage.url().split("/").pop()!.split("?")[0];

      // Staff inventory table & gallery check
      await staffPage.goto(`/staff/${demoOrgId}/inventory`);
      await expect(staffPage.getByText(/Forest-green insulated steel bottle/i)).toBeVisible();
      await staffPage.getByRole("button", { name: /Gallery/i }).click();
      await expect(staffPage.getByText(/Forest-green insulated steel bottle/i)).toBeVisible();

      // Re-open item detail -> Photos tab -> upload JPEG with EXIF metadata -> prepare & approve preview
      await staffPage.goto(`/staff/${demoOrgId}/inventory/${intakeItemId}?tab=photos`);
      await staffPage.locator('input[type="file"]').setInputFiles(manifest.assets.validExifJpg);
      await staffPage.getByRole("button", { name: /Upload private photograph/i }).click();
      await expect(staffPage.getByRole("button", { name: /Prepare preview/i })).toBeVisible({ timeout: 15_000 });
      await staffPage.getByRole("button", { name: /Prepare preview/i }).click();
      await expect(staffPage.getByRole("button", { name: /Inspect & approve/i })).toBeVisible({ timeout: 15_000 });
      await staffPage.getByRole("button", { name: /Inspect & approve/i }).click();
      const dialog = staffPage.getByRole("dialog");
      await expect(dialog).toBeVisible();
      await dialog.getByRole("checkbox", { name: /I inspected this preview/i }).check();
      await dialog.getByRole("button", { name: /^Approve photograph$/i }).click();
      await expect(staffPage.getByText(/Approved preview/i)).toBeVisible({ timeout: 15_000 });

      // Custody transfer while HELD from North Gate -> Central Library Desk
      await staffPage.goto(`/staff/${demoOrgId}/inventory/${intakeItemId}?tab=custody`);
      await staffPage
        .getByLabel(/Destination custody location/i)
        .selectOption(manifest.orgs.demo.locations.mainLibrary.id);
      await staffPage.getByRole("button", { name: /Review & transfer custody/i }).click();
      const transferDialog = staffPage.getByRole("dialog");
      await transferDialog.getByRole("button", { name: /Confirm transfer/i }).click();
      await expect(staffPage.getByText(/Custody transferred to/i)).toBeVisible({ timeout: 15_000 });

      // Publication request by staff1 -> independent org_admin approval (separation of duty for publication_admin_required categories)
      await staffPage.goto(`/staff/${demoOrgId}/inventory/${intakeItemId}?tab=publication`);
      await staffPage.getByRole("button", { name: /Prepare publication review/i }).click();
      await staffPage
        .getByLabel(/Reviewed public English description/i)
        .fill("Dark green stainless bottle with loop lid");
      await staffPage.getByLabel(/Reviewed public Malayalam description/i).fill("കടും പച്ച സ്റ്റീൽ ബോട്ടിൽ");
      await staffPage.getByLabel(/I reviewed the public-safe text/i).check();
      await staffPage.getByRole("button", { name: /^Request review$/i }).click();
      await staffPage.getByRole("dialog").getByRole("button", { name: /Submit review request/i }).click();
      await expect(staffPage.getByText(/A different organization administrator must decide/i)).toBeVisible({
        timeout: 15_000,
      });

      expect(sTelemetry.consoleErrors).toEqual([]);
      expect(sTelemetry.serverErrors).toEqual([]);
    } finally {
      await staffCtx.close();
    }

    // Independent assigned org_admin completes sensitive publication approval
    const adminCtx = await createActorContext(browser);
    const adminPage = await adminCtx.newPage();
    const aTelemetry = attachTelemetry(adminPage);
    try {
      await signInViaUi(adminPage, manifest.actors.adminAssigned, manifest.password);
      await adminPage.goto(`/staff/${demoOrgId}/inventory/${intakeItemId}?tab=publication`);
      await expect(adminPage.getByLabel(/I have inspected the public description/i)).toBeVisible({
        timeout: 15_000,
      });
      await adminPage.getByLabel(/I have inspected the public description/i).check();
      await adminPage.getByRole("button", { name: /Approve sensitive publication/i }).click();
      const pubConfirm = adminPage.getByRole("dialog");
      await pubConfirm.getByRole("button", { name: /Confirm decision/i }).click();
      await expect(adminPage.getByText(/Listed/i).first()).toBeVisible({ timeout: 15_000 });

      // Explicitly invoke documented backend CLI embedding refresh on isolated PG16 55444 (FE-G08)
      const projectRoot = path.resolve(process.cwd(), "..");
      execFileSync(
        path.join(projectRoot, ".venv-ai/bin/python"),
        [path.join(projectRoot, "backend/manage.py"), "refresh_embeddings"],
        { env: process.env, stdio: "pipe", timeout: 45_000 },
      );

      expect(aTelemetry.consoleErrors).toEqual([]);
      expect(aTelemetry.serverErrors).toEqual([]);
    } finally {
      await adminCtx.close();
    }

    // Verify public catalog & live AI search reflect the newly published + embedded item without private fields
    const ownerCtx = await createSignedInContext(browser, manifest.actors.owner1, manifest.password);
    const ownerPage = await ownerCtx.newPage();
    try {
      await ownerPage.goto(`/search/match/${intakeItemId}`);
      await expect(ownerPage.getByText(/Dark green stainless bottle with loop lid/i)).toBeVisible();
      await expect(ownerPage.locator("main")).not.toContainText("SER-BOTTLE-992");
      await expect(ownerPage.locator("main")).not.toContainText("Small dent near base rim");

      await ownerPage.goto("/search");
      await ownerPage.getByLabel(/Central Library Desk/i).check();
      await ownerPage.getByLabel(/^Describe what you lost/i).fill("Dark green stainless bottle");
      await ownerPage.getByRole("button", { name: /^Search archive$/i }).click();
      await expect(ownerPage.locator("article").getByText(/Dark green stainless bottle with loop lid/i).first()).toBeVisible({
        timeout: 30_000,
      });
    } finally {
      await ownerCtx.close();
    }
  });

  test("executes complete claim, evidence request, competing-claim isolation, handover reschedule/release, Together again recovery & post-return exclusion", async ({
    browser,
  }) => {
    test.setTimeout(105_000);
    const walletItemId = manifest.demoItems.wallet.id;
    const demoOrgId = manifest.orgs.demo.id;

    // Keep distinct browser contexts open cleanly across roles without re-triggering single-identity login throttles
    const owner1Ctx = await createSignedInContext(browser, manifest.actors.owner1, manifest.password);
    const owner1Page = await owner1Ctx.newPage();
    const o1Tel = attachTelemetry(owner1Page);

    const staffCtx = await createSignedInContext(browser, manifest.actors.staff1, manifest.password);
    const staffPage = await staffCtx.newPage();
    const sTel = attachTelemetry(staffPage);

    let owner1ClaimId = "";
    try {
      // 1. Owner1 submits ownership claim + evidence from match detail
      await owner1Page.goto(`/search/match/${walletItemId}`);
      await owner1Page.getByRole("link", { name: /Start ownership claim/i }).click();
      await expect(owner1Page).toHaveURL(new RegExp(`/owner/claims/new\\?item=${walletItemId}`));

      await owner1Page
        .getByLabel(/Distinguishing ownership details/i)
        .fill("Brown leather wallet with monogram K inside pocket");
      await owner1Page.locator('input[type="file"]').setInputFiles(manifest.assets.validWalletPng);
      await owner1Page.getByRole("button", { name: /Review & submit claim/i }).click();
      const confirmClaim = owner1Page.getByRole("dialog");
      await confirmClaim.getByRole("button", { name: /Submit ownership claim/i }).click();

      await expect(owner1Page).toHaveURL(/\/owner\/claims\/[0-9a-f-]+$/, { timeout: 20_000 });
      owner1ClaimId = owner1Page.url().split("/").pop()!;

      // 2. Competing claimant submits second claim and verifies direct private evidence isolation (404)
      const owner2Ctx = await createActorContext(browser);
      const owner2Page = await owner2Ctx.newPage();
      try {
        await signInViaUi(owner2Page, manifest.actors.owner2, manifest.password);
        await owner2Page.goto(`/owner/claims/new?item=${walletItemId}`);
        await owner2Page
          .getByLabel(/Distinguishing ownership details/i)
          .fill("Brown wallet left near cafe tables");
        await owner2Page.getByRole("button", { name: /Review & submit claim/i }).click();
        await owner2Page.getByRole("dialog").getByRole("button", { name: /Submit ownership claim/i }).click();
        await expect(owner2Page).toHaveURL(/\/owner\/claims\/[0-9a-f-]+$/, { timeout: 20_000 });

        const foreignClaimAttempt = await owner2Page.evaluate(async (cId) => {
          const cRes = await fetch(`/api/v1/owner/claims/${cId}/`);
          const eRes = await fetch(`/api/v1/owner/claims/${cId}/evidence/`);
          return [cRes.status, eRes.status];
        }, owner1ClaimId);
        expect(foreignClaimAttempt).toEqual([404, 404]);
      } finally {
        await owner2Ctx.close();
      }

      // 3. Staff starts review, requests additional evidence
      await staffPage.goto(`/staff/${demoOrgId}/claims/${owner1ClaimId}`);
      await expect(staffPage.getByText(/1 competing claim|1 other active claim/i).first()).toBeVisible({ timeout: 15_000 });

      await staffPage.getByRole("button", { name: /Start review \(ordinary\)/i }).click();
      await staffPage.getByRole("dialog").getByRole("button", { name: /Start verification review/i }).click();
      await expect(staffPage.getByText(/Under review/i).first()).toBeVisible({ timeout: 15_000 });

      // Request additional evidence first
      await staffPage.getByLabel(/Verification notes/i).fill("Clarify inner card slot color.");
      await staffPage.getByRole("button", { name: /Request additional evidence/i }).click();
      await staffPage.getByRole("dialog").getByRole("button", { name: /^Request additional evidence$/i }).click();
      await expect(staffPage.getByText(/Evidence requested/i).first()).toBeVisible({ timeout: 15_000 });

      // Owner1 submits requested follow-up evidence
      await owner1Page.goto(`/owner/claims/${owner1ClaimId}`);
      await expect(owner1Page.getByText(/Additional details requested/i).first()).toBeVisible();
      await owner1Page
        .getByLabel(/Additional distinguishing statement/i)
        .fill("Inner card sleeve has cream canvas lining.");
      await owner1Page.getByRole("button", { name: /Submit additional evidence/i }).click();
      await expect(owner1Page.getByText(/cream canvas lining/i)).toBeVisible({ timeout: 15_000 });

      // Staff1 approves, schedules handover, cancels once preserving approval, reschedules, enforces release guard, and completes return
      await staffPage.goto(`/staff/${demoOrgId}/claims/${owner1ClaimId}`);
      await staffPage.getByLabel(/Verification notes/i).fill("Confirmed monogram & canvas sleeve.");
      await staffPage.getByRole("button", { name: /Approve & reserve item/i }).click();
      await staffPage.getByRole("dialog").getByRole("button", { name: /Approve & reserve item/i }).click();
      await expect(staffPage.getByText(/Approved/i).first()).toBeVisible({ timeout: 15_000 });

      await staffPage.goto(`/staff/${demoOrgId}/handovers`);
      const selectBtns = staffPage.getByRole("button", { name: /Select to schedule/i });
      if ((await selectBtns.count()) > 0) {
        await selectBtns.first().click();
      }
      await staffPage.getByRole("radio", { name: /Immediate desk pickup/i }).check();
      await staffPage.getByRole("button", { name: /Confirm handover schedule/i }).click();
      await staffPage.getByRole("dialog").getByRole("button", { name: /Schedule pickup/i }).click();
      await expect(staffPage.getByText(/scheduled/i).first()).toBeVisible({ timeout: 15_000 });

      // Reschedule flow (cancels preserving approval + creates new pickup slot)
      await staffPage.getByRole("button", { name: /^Reschedule$/i }).first().click();
      const reschedDialog = staffPage.getByRole("dialog");
      await reschedDialog.getByRole("radio", { name: /Immediate desk pickup/i }).check();
      await reschedDialog.getByRole("button", { name: /Confirm reschedule/i }).click();
      await expect(reschedDialog).toBeHidden({ timeout: 15_000 });
      await expect(staffPage.getByText(/Appointment rescheduled cleanly/i)).toBeVisible({ timeout: 15_000 });
      await expect(staffPage.getByRole("link", { name: /Open release verification/i })).toBeVisible({
        timeout: 15_000,
      });

      await staffPage.getByRole("link", { name: /Open release verification/i }).click();
      await expect(staffPage).toHaveURL(/\/release$/);

      // Required confirmation negative guard: button stays disabled or blocked until both checks ticked
      const completeBtn = staffPage.getByRole("button", { name: /Confirm release & mark returned/i });
      await expect(completeBtn).toBeDisabled();

      await staffPage.getByRole("checkbox", { name: /Confirm approved claimant identity in person/i }).check();
      await staffPage.getByRole("checkbox", { name: /Item inspected and physical receipt acknowledged/i }).check();
      await completeBtn.click();
      await staffPage.getByRole("dialog").getByRole("button", { name: /Confirm release & mark returned/i }).click();
      await expect(staffPage.getByText(/Returned|Completed/i).first()).toBeVisible({ timeout: 15_000 });

      expect(sTel.consoleErrors).toEqual([]);
      expect(sTel.serverErrors).toEqual([]);

      // 4. Owner1 verifies "Together again." in EN + ML on /owner/recovery & verifies returned item is excluded from AI Search
      await owner1Page.goto("/owner/recovery");
      await expect(owner1Page.getByRole("heading", { name: "Together again." })).toBeVisible({
        timeout: 15_000,
      });
      await owner1Page.getByRole("button", { name: "മലയാളം" }).first().click();
      await expect(owner1Page.getByRole("heading", { name: "വീണ്ടും ഒത്തുചേർന്നു." })).toBeVisible();
      await owner1Page.getByRole("button", { name: "English" }).first().click();

      // Repeat AI search for wallet -> excluded cleanly!
      await owner1Page.goto("/search");
      await owner1Page.getByLabel(/Central Library Desk/i).check();
      await owner1Page.getByLabel(/^Describe what you lost/i).fill("Brown bifold leather wallet with tonal stitched trim");
      await owner1Page.getByRole("button", { name: /^Search archive$/i }).click();
      await expect(owner1Page.getByRole("heading", { name: "No close match." })).toBeVisible({
        timeout: 30_000,
      });

      expect(o1Tel.consoleErrors).toEqual([]);
      expect(o1Tel.serverErrors).toEqual([]);
    } finally {
      await staffCtx.close();
      await owner1Ctx.close();
    }
  });
});
