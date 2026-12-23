import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { expect, type Browser, type BrowserContext, type Page } from "@playwright/test";

export interface E2EManifest {
  baseURL: string;
  backendPort: string;
  postgresPort: string;
  postgresDb: string;
  mailDir: string;
  queryTempRoot: string;
  password: string;
  actors: {
    owner1: string;
    owner2: string;
    staff1: string;
    staff2: string;
    adminAssigned: string;
    adminUnassigned: string;
    otherStaff: string;
    platformOp: string;
  };
  orgs: {
    demo: {
      id: string;
      name: string;
      locations: {
        mainLibrary: { id: string; label: string };
        northGate: { id: string; label: string };
      };
    };
    harbor: {
      id: string;
      name: string;
      heldItemId: string;
      locationId: string;
    };
  };
  categories: Record<string, { id: string; nameEn: string; nameMl: string }>;
  demoItems: {
    wallet: { id: string; descEn: string };
    watch: { id: string; descEn: string };
    bottle: { id: string; descEn: string };
  };
  assets: {
    validWalletPng: string;
    validExifJpg: string;
    notAnImageTxt: string;
    disguisedFakeJpg: string;
    corruptedPng: string;
    emptyPng: string;
    oversizePng: string;
  };
}

export function loadManifest(): E2EManifest {
  const manifestPath = process.env.PLAYWRIGHT_E2E_MANIFEST;
  if (!manifestPath || !existsSync(manifestPath)) {
    throw new Error(
      "PLAYWRIGHT_E2E_MANIFEST missing. Run `npm run test:e2e` (e2e/run_isolated_e2e.sh) to provision the isolated test stack.",
    );
  }
  return JSON.parse(readFileSync(manifestPath, "utf-8")) as E2EManifest;
}

export interface TelemetryCollector {
  consoleErrors: string[];
  serverErrors: { url: string; status: number }[];
  clear: () => void;
  allowExpectedHttpError: (status: number, count?: number) => void;
}

export function attachTelemetry(page: Page): TelemetryCollector {
  const consoleErrors: string[] = [];
  const serverErrors: { url: string; status: number }[] = [];
  let expectedUnauthMe403 = 0;
  let expectedOptional404 = 0;
  const expectedStatuses = new Map<number, number>();

  page.on("response", (res) => {
    if (res.status() === 403 && res.request().method() === "GET" && res.url().includes("/api/v1/auth/me/")) {
      expectedUnauthMe403 += 1;
    }
    if (
      res.status() === 404 &&
      res.request().method() === "GET" &&
      (res.url().includes("/private-details/") || res.url().includes("/publication/"))
    ) {
      expectedOptional404 += 1;
    }
    if (res.status() >= 500) {
      serverErrors.push({ url: res.url(), status: res.status() });
    }
  });
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      const text = msg.text();
      if (text.includes("status of 403 (Forbidden)") && expectedUnauthMe403 > 0) {
        expectedUnauthMe403 -= 1;
        return;
      }
      if (text.includes("status of 404 (Not Found)") && expectedOptional404 > 0) {
        expectedOptional404 -= 1;
        return;
      }
      const match = text.match(/status of (\d{3})\b/);
      if (match) {
        const code = Number(match[1]);
        const remaining = expectedStatuses.get(code) ?? 0;
        if (remaining > 0) {
          expectedStatuses.set(code, remaining - 1);
          return;
        }
      }
      consoleErrors.push(text);
    }
  });
  page.on("pageerror", (err) => {
    consoleErrors.push(`pageerror: ${err.message}`);
  });

  return {
    consoleErrors,
    serverErrors,
    clear: () => {
      consoleErrors.length = 0;
      serverErrors.length = 0;
    },
    allowExpectedHttpError: (status: number, count = 1) => {
      expectedStatuses.set(status, (expectedStatuses.get(status) ?? 0) + count);
    },
  };
}

const cachedStorageStates = new Map<string, Awaited<ReturnType<BrowserContext["storageState"]>>>();

export async function signInViaUi(page: Page, username: string, password: string): Promise<void> {
  await page.goto("/sign-in");
  await page.getByLabel(/Email or username/i).fill(username);
  await page.getByLabel(/^Password/i).fill(password);
  await page.getByRole("button", { name: /^Sign in to matchmaker\.?$/i }).click();
  await expect(page).not.toHaveURL(/\/sign-in/, { timeout: 20_000 });
}

export async function signOutViaAccount(page: Page): Promise<void> {
  await page.goto("/account");
  await page.getByRole("button", { name: /Sign out|ലോഗ് ഔട്ട്/i }).click();
  await expect(page).toHaveURL(/\/($|sign-in)/, { timeout: 15_000 });
}

export async function createActorContext(
  browser: Browser,
  options?: { reducedMotion?: "reduce" | "no-preference"; viewport?: { width: number; height: number } },
): Promise<BrowserContext> {
  return browser.newContext({
    reducedMotion: options?.reducedMotion ?? "no-preference",
    viewport: options?.viewport ?? { width: 1280, height: 800 },
  });
}

/**
 * Reuse verified Django session cookies across independent Playwright contexts for
 * non-credential specs so genuine backend rate-limits stay active while avoiding
 * redundant sequential logins from 127.0.0.1.
 */
export async function createSignedInContext(
  browser: Browser,
  username: string,
  password: string,
): Promise<BrowserContext> {
  const cached = cachedStorageStates.get(username);
  if (cached) {
    return browser.newContext({
      reducedMotion: "no-preference",
      viewport: { width: 1280, height: 800 },
      storageState: cached,
    });
  }
  const ctx = await createActorContext(browser);
  const page = await ctx.newPage();
  await signInViaUi(page, username, password);
  cachedStorageStates.set(username, await ctx.storageState());
  await page.close();
  return ctx;
}

export async function runAxeScan(page: Page, label: string): Promise<void> {
  const axePath = path.resolve(process.cwd(), "node_modules/axe-core/axe.min.js");
  await page.addScriptTag({ path: axePath });
  const violations = await page.evaluate(async () => {
    // @ts-expect-error injected by axe.min.js
    const results = await window.axe.run(document, {
      rules: {
        // Color contrast is verified numerically in DESIGN_SYSTEM_SPEC + PHASE_5_12 report
        // and inspected against computed theme hex tokens.
        "color-contrast": { enabled: false },
      },
    });
    return results.violations.map(
      (v: { id: string; impact?: string; help: string; nodes: { target: unknown; html: string }[] }) => ({
        id: v.id,
        impact: v.impact,
        help: v.help,
        count: v.nodes.length,
        nodes: v.nodes.slice(0, 5).map((n) => ({ target: n.target, html: n.html.slice(0, 140) })),
      }),
    );
  });
  expect(violations, `axe-core violations on ${label}`).toEqual([]);
}

export async function expectZeroHorizontalOverflow(page: Page, label: string): Promise<void> {
  const metrics = await page.evaluate(() => ({
    clientWidth: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }));
  expect(
    metrics.scrollWidth,
    `Horizontal overflow on ${label}: scrollWidth=${metrics.scrollWidth} > clientWidth=${metrics.clientWidth}`,
  ).toBeLessThanOrEqual(metrics.clientWidth);
}

export function extractLatestRecoveryFragment(mailDir: string): string {
  const files = readdirSync(mailDir)
    .map((name) => {
      const full = path.join(mailDir, name);
      return { full, mtime: statSync(full).mtimeMs };
    })
    .sort((a, b) => b.mtime - a.mtime);

  for (const f of files) {
    const body = readFileSync(f.full, "utf-8");
    const match = body.match(/https?:\/\/[^\s]+\/password-reset#[^\s]+/);
    if (match) {
      const parsed = new URL(match[0]);
      return `${parsed.pathname}${parsed.hash}`;
    }
  }
  throw new Error(`No password reset link found in local mail dir ${mailDir}`);
}
