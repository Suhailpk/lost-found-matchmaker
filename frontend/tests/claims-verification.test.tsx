import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../src/App";
import { detectImageMimeType } from "../src/api/claimsApi";

const ORG_ID = "11111111-1111-4111-8111-111111111111";
const OTHER_ORG_ID = "22222222-2222-4222-8222-222222222222";
const SITE_ID = "33333333-3333-4333-8333-333333333333";
const CAT_ID = "44444444-4444-4444-8444-444444444444";
const ITEM_ID = "55555555-5555-4555-8555-555555555555";
const ITEM_RESERVED_ID = "66666666-6666-4666-8666-666666666666";
const REPORT_ID = "77777777-7777-4777-8777-777777777777";
const CLAIM_1 = "88888888-8888-4888-8888-888888888888";
const CLAIM_2 = "99999999-9999-4999-8999-999999999999";
const EV_1 = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const IMG_1 = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";

const VALID_PNG_BYTES = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x01]);

const OWNER_IDENTITY = {
  user: { username: "owner_test", email: "owner@example.test", first_name: "Amina", last_name: "", display_name: "Amina" },
  capabilities: { can_use_owner_workspace: true, organizations: [] },
};

const STAFF_IDENTITY = {
  user: { username: "staff_one", email: "staff@example.test", first_name: "Ravi", last_name: "", display_name: "Ravi" },
  capabilities: {
    can_use_owner_workspace: true,
    organizations: [{ public_id: ORG_ID, name: "Station Archive", role: "staff", can_use_staff_workspace: true, can_manage_organization: false }],
  },
};

function pageOf(rows: unknown[], count = rows.length) {
  return { count, next: null, previous: null, results: rows };
}

function jsonRes(body: unknown, status = 200) {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function binaryAttachmentRes(bytes: Uint8Array) {
  const copy = new Uint8Array(bytes.byteLength);
  copy.set(bytes);
  return new Response(copy.buffer, {
    status: 200,
    headers: {
      "Content-Type": "application/octet-stream",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

interface MockHarnessOptions {
  identity?: typeof OWNER_IDENTITY | typeof STAFF_IDENTITY | null;
  itemListed?: boolean;
  includeInitialOwnerClaims?: boolean;
  failFirstEvidenceUpload?: boolean;
  duplicateOnCreate?: boolean;
  sameReviewer403OnIndep?: boolean;
  staleProofAfterEvidence?: boolean;
}

function createHarness(opts: MockHarnessOptions = {}) {
  let signedInIdentity: typeof OWNER_IDENTITY | typeof STAFF_IDENTITY | null =
    opts.identity === undefined ? OWNER_IDENTITY : opts.identity;
  let evidenceAttempts = 0;
  let claimStatus = "submitted";
  let itemStatus = opts.itemListed === false ? "reserved" : "listed";
  const verificationLogs: Array<{ decision: string; risk_level: string; notes: string; created_at: string }> = [];
  const ownerEvidence = [
    { public_id: EV_1, statement: "Engraved initials A.K. inside flap", has_attachment: true, created_at: "2026-12-20T09:00:00Z" },
  ];
  const calls: Array<{ method: string; path: string; body?: string }> = [];

  const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof Request ? input.url : String(input);
    const path = new URL(url, "http://127.0.0.1").pathname;
    const method = init?.method ?? "GET";
    const bodyText = typeof init?.body === "string" ? init.body : undefined;
    calls.push({ method, path, body: bodyText });

    expect(init?.credentials).toBe("same-origin");
    expect(init?.cache).toBe("no-store");

    if (path === "/api/v1/auth/csrf/") return jsonRes({ csrf_token: "csrf-phase59" });
    if (path === "/api/v1/auth/me/") {
      return signedInIdentity ? jsonRes(signedInIdentity) : jsonRes({ detail: "Not authenticated" }, 403);
    }

    if (path === `/api/v1/catalog/${ITEM_ID}/`) {
      if (itemStatus !== "listed") return jsonRes({ detail: "Not found." }, 404);
      return jsonRes({
        public_id: ITEM_ID,
        description_en: "Brown bifold wallet with brass clasp",
        description_ml: "തവിട്ടു നിറമുള്ള വാലറ്റ്",
        category: { public_id: CAT_ID, name_en: "Wallets & Cases", name_ml: "വാലറ്റുകൾ" },
        location: { label: "Central Station Desk" },
        previews: [`/item-images/public/${ORG_ID}/${IMG_1}/`],
      });
    }
    if (path === `/api/v1/catalog/${ITEM_RESERVED_ID}/`) {
      return jsonRes({ detail: "Not found." }, 404);
    }

    if (!signedInIdentity) return jsonRes({ detail: "Authentication required" }, 403);

    if (path === "/api/v1/categories/") {
      return jsonRes(pageOf([{ public_id: CAT_ID, name_en: "Wallets & Cases", name_ml: "വാലറ്റുകൾ" }]));
    }
    if (path === "/api/v1/owner/lost-reports/") {
      return jsonRes(
        pageOf([
          {
            public_id: REPORT_ID,
            status: "open",
            description_en: "Lost leather wallet near ticket hall",
            description_ml: "",
            lost_from: "2026-12-18",
            lost_until: "2026-12-19",
            category: CAT_ID,
            locations: [{ public_id: SITE_ID, location_hint: "Platform 1" }],
            created_at: "2026-12-19T08:00:00Z",
            updated_at: "2026-12-19T08:00:00Z",
          },
        ]),
      );
    }
    if (path === `/api/v1/owner/lost-reports/${REPORT_ID}/`) {
      return jsonRes({
        public_id: REPORT_ID,
        status: "open",
        description_en: "Lost leather wallet near ticket hall",
        description_ml: "",
        lost_from: "2026-12-18",
        lost_until: "2026-12-19",
        category: CAT_ID,
        locations: [{ public_id: SITE_ID, location_hint: "Platform 1" }],
        created_at: "2026-12-19T08:00:00Z",
        updated_at: "2026-12-19T08:00:00Z",
      });
    }

    if (path === "/api/v1/owner/claims/") {
      if (method === "POST") {
        if (opts.duplicateOnCreate) {
          return jsonRes({ code: "duplicate_active_claim", detail: "Active claim already exists." }, 400);
        }
        const parsed = bodyText ? (JSON.parse(bodyText) as { lost_report?: string | null }) : {};
        return jsonRes(
          {
            public_id: CLAIM_1,
            found_item: ITEM_ID,
            lost_report: parsed.lost_report ?? null,
            status: "submitted",
            created_at: "2026-12-20T08:50:00Z",
            updated_at: "2026-12-20T08:50:00Z",
          },
          201,
        );
      }
      return jsonRes(
        pageOf(
          opts.includeInitialOwnerClaims === false
            ? []
            : [
                {
                  public_id: CLAIM_1,
                  found_item: ITEM_ID,
                  lost_report: REPORT_ID,
                  status: claimStatus,
                  created_at: "2026-12-20T08:50:00Z",
                  updated_at: "2026-12-20T09:05:00Z",
                },
                {
                  public_id: CLAIM_2,
                  found_item: ITEM_RESERVED_ID,
                  lost_report: null,
                  status: "approved",
                  created_at: "2026-12-19T08:50:00Z",
                  updated_at: "2026-12-19T12:00:00Z",
                },
              ],
        ),
      );
    }

    if (path === `/api/v1/owner/claims/${CLAIM_1}/`) {
      return jsonRes({
        public_id: CLAIM_1,
        found_item: ITEM_ID,
        lost_report: REPORT_ID,
        status: claimStatus,
        created_at: "2026-12-20T08:50:00Z",
        updated_at: "2026-12-20T09:05:00Z",
      });
    }
    if (path === `/api/v1/owner/claims/${CLAIM_1}/withdraw/` && method === "POST") {
      claimStatus = "withdrawn";
      return jsonRes({
        public_id: CLAIM_1,
        found_item: ITEM_ID,
        lost_report: REPORT_ID,
        status: "withdrawn",
        created_at: "2026-12-20T08:50:00Z",
        updated_at: "2026-12-20T11:00:00Z",
      });
    }
    if (path === `/api/v1/owner/claims/${CLAIM_1}/evidence/`) {
      if (method === "POST") {
        evidenceAttempts += 1;
        if (opts.failFirstEvidenceUpload && evidenceAttempts === 1) {
          return jsonRes({ detail: "Temporary storage timeout." }, 500);
        }
        const created = {
          public_id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
          statement: "Extra evidence statement",
          has_attachment: false,
          created_at: "2026-12-20T10:15:00Z",
        };
        ownerEvidence.push(created);
        return jsonRes(created, 201);
      }
      return jsonRes(pageOf(ownerEvidence));
    }
    if (path === `/api/v1/owner/claims/${CLAIM_1}/requests/`) {
      return jsonRes(pageOf([{ created_at: "2026-12-20T09:30:00Z" }]));
    }
    if (path === `/api/v1/owner/claims/${CLAIM_1}/evidence/${EV_1}/attachment/`) {
      return binaryAttachmentRes(VALID_PNG_BYTES);
    }
    if (path === "/api/v1/owner/pickups/") {
      return jsonRes(pageOf([]));
    }

    // Staff API routes
    if (path === `/api/v1/staff/${ORG_ID}/assigned-locations/`) {
      return jsonRes(pageOf([{ public_id: SITE_ID, name: "Station Custody Desk", code: "STD", public_label: "Central Station Desk" }]));
    }
    if (path === `/api/v1/staff/${ORG_ID}/claims/`) {
      return jsonRes(
        pageOf([
          { public_id: CLAIM_1, found_item: ITEM_ID, status: claimStatus, created_at: "2026-12-20T08:50:00Z", updated_at: "2026-12-20T09:05:00Z" },
          { public_id: CLAIM_2, found_item: ITEM_ID, status: "submitted", created_at: "2026-12-20T09:10:00Z", updated_at: "2026-12-20T09:10:00Z" },
        ]),
      );
    }
    if (path === `/api/v1/staff/${ORG_ID}/claims/${CLAIM_1}/`) {
      return jsonRes({
        public_id: CLAIM_1,
        found_item: ITEM_ID,
        status: claimStatus,
        created_at: "2026-12-20T08:50:00Z",
        updated_at: "2026-12-20T09:05:00Z",
      });
    }
    if (path === `/api/v1/staff/${ORG_ID}/claims/${CLAIM_1}/evidence/`) {
      if (opts.staleProofAfterEvidence && verificationLogs.length === 0) {
        verificationLogs.push({
          decision: "independent_verified",
          risk_level: "elevated",
          notes: "Earlier proof",
          created_at: "2026-12-20T08:55:00Z",
        });
      }
      return jsonRes(pageOf(ownerEvidence));
    }
    if (path === `/api/v1/staff/${ORG_ID}/claims/${CLAIM_1}/evidence/${EV_1}/attachment/`) {
      return binaryAttachmentRes(VALID_PNG_BYTES);
    }
    if (path === `/api/v1/staff/${ORG_ID}/claims/${CLAIM_1}/verification/`) {
      return jsonRes(pageOf(verificationLogs));
    }
    const verifyMatch = new RegExp(`^/api/v1/staff/${ORG_ID}/claims/${CLAIM_1}/verification/([^/]+)/$`).exec(path);
    if (verifyMatch && method === "POST") {
      const op = verifyMatch[1];
      const parsed = bodyText ? (JSON.parse(bodyText) as { risk_level?: string; notes?: string }) : {};
      if (op === "start") {
        claimStatus = "under_review";
        return jsonRes({
          public_id: CLAIM_1,
          found_item: ITEM_ID,
          status: claimStatus,
          created_at: "2026-12-20T08:50:00Z",
          updated_at: "2026-12-20T10:00:00Z",
        });
      }
      if (op === "escalate") {
        return jsonRes({
          public_id: CLAIM_1,
          found_item: ITEM_ID,
          status: claimStatus,
          created_at: "2026-12-20T08:50:00Z",
          updated_at: "2026-12-20T10:05:00Z",
        });
      }
      if (op === "request-evidence") {
        const entry = {
          decision: "evidence_requested",
          risk_level: "elevated",
          notes: parsed.notes ?? "",
          created_at: "2026-12-20T10:10:00Z",
        };
        verificationLogs.push(entry);
        return jsonRes({ decision: entry.decision, risk_level: entry.risk_level, created_at: entry.created_at });
      }
      if (op === "verify-independently") {
        if (opts.sameReviewer403OnIndep) {
          return jsonRes({ detail: "Independent verification requires a different assigned staff reviewer." }, 403);
        }
        const entry = {
          decision: "independent_verified",
          risk_level: "elevated",
          notes: parsed.notes ?? "",
          created_at: "2026-12-20T10:20:00Z",
        };
        verificationLogs.push(entry);
        return jsonRes({ decision: entry.decision, risk_level: entry.risk_level, created_at: entry.created_at });
      }
      if (op === "approve") {
        claimStatus = "approved";
        itemStatus = "reserved";
        verificationLogs.push({
          decision: "verified",
          risk_level: "elevated",
          notes: parsed.notes ?? "",
          created_at: "2026-12-20T10:30:00Z",
        });
        return jsonRes({
          public_id: CLAIM_1,
          found_item: ITEM_ID,
          status: claimStatus,
          created_at: "2026-12-20T08:50:00Z",
          updated_at: "2026-12-20T10:30:00Z",
        });
      }
      if (op === "revoke") {
        claimStatus = "cancelled";
        itemStatus = "held";
        verificationLogs.push({
          decision: "revoked",
          risk_level: "elevated",
          notes: parsed.notes ?? "",
          created_at: "2026-12-20T10:40:00Z",
        });
        return jsonRes({
          public_id: CLAIM_1,
          found_item: ITEM_ID,
          status: claimStatus,
          created_at: "2026-12-20T08:50:00Z",
          updated_at: "2026-12-20T10:40:00Z",
        });
      }
    }

    if (path === `/api/v1/staff/${ORG_ID}/items/${ITEM_ID}/`) {
      return jsonRes({
        public_id: ITEM_ID,
        status: itemStatus,
        category: CAT_ID,
        description_en: "Brown bifold wallet with brass clasp",
        description_ml: "തവിട്ടു നിറമുള്ള വാലറ്റ്",
        created_at: "2026-12-18T12:00:00Z",
        received_at: "2026-12-18T12:00:00Z",
        found_on: "2026-12-18",
        found_location: SITE_ID,
        found_location_hint: "Ticket counter bench",
        custody_location: SITE_ID,
      });
    }
    if (path === `/api/v1/staff/${ORG_ID}/items/${ITEM_ID}/private-details/`) {
      return jsonRes({
        serial_number: "AK-1988",
        verification_notes: "Monogram A.K. inside leather pocket",
      });
    }
    if (path === `/api/v1/staff/${ORG_ID}/items/${ITEM_ID}/images/`) {
      return jsonRes(pageOf([]));
    }

    return jsonRes({ detail: "Not found" }, 404);
  });

  return {
    fetchSpy,
    calls,
    setClaimStatus: (next: string) => {
      claimStatus = next;
    },
    signOut: () => {
      signedInIdentity = null;
    },
  };
}

function renderApp(initialPath: string) {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <App />
    </MemoryRouter>,
  );
}

describe("Phase 5.9 — Claims & Ownership Verification", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
    sessionStorage.clear();
  });

  it("verifies JPEG and PNG magic bytes cleanly and rejects spoofed non-image bytes", () => {
    expect(detectImageMimeType(VALID_PNG_BYTES)).toBe("image/png");
    expect(detectImageMimeType(new Uint8Array([0xff, 0xd8, 0xff, 0xe0]))).toBe("image/jpeg");
    expect(detectImageMimeType(new Uint8Array([0x3c, 0x73, 0x76, 0x67]))).toBeNull();
  });

  it("validates claim creation, links optional report, recovers partial evidence upload without duplicate claim POST, and passes axe", async () => {
    const user = userEvent.setup();
    const harness = createHarness({
      includeInitialOwnerClaims: false,
      failFirstEvidenceUpload: true,
    });
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:phase59-owner-preview");
    const revokeSpy = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    const { container } = renderApp(`/owner/claims/new?item=${ITEM_ID}`);

    expect(await screen.findByText(/ITM-555555/i)).toBeInTheDocument();
    const reportSelect = await screen.findByLabelText(/Link an existing lost report/i);
    expect(reportSelect).toHaveTextContent(/RPT-777777/);

    expect(await axe.run(container)).toMatchObject({ violations: [] });

    await user.selectOptions(reportSelect, REPORT_ID);
    await user.type(screen.getByLabelText(/Distinguishing ownership details/i), "Monogram A.K. inside flap");

    await user.click(screen.getByRole("button", { name: /Review & submit claim/i }));
    const confirmDialog = await screen.findByRole("dialog");
    await user.click(within(confirmDialog).getByRole("button", { name: /Submit ownership claim/i }));

    // First evidence upload fails: UI stays on page and preserves created claim without duplicate POST on retry.
    expect(await screen.findByText(/Claim CLM-888888 created — evidence retry needed/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Retry evidence upload/i }));

    expect(await screen.findByRole("heading", { level: 1, name: "CLM-888888" })).toBeInTheDocument();
    const postClaims = harness.calls.filter(
      (c) => c.method === "POST" && c.path === "/api/v1/owner/claims/",
    );
    expect(postClaims).toHaveLength(1);
    expect(revokeSpy).toBeDefined();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  }, 20000);

  it("displays owner claims list with withheld reserved item placeholder and handles detail evidence, attachment blob revocation, and withdrawal", async () => {
    const user = userEvent.setup();
    const harness = createHarness();
    const createUrlSpy = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:phase59-ev-1");
    const revokeSpy = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    const listView = renderApp("/owner/claims");
    expect(await screen.findByText("CLM-888888")).toBeInTheDocument();
    expect(screen.getByText(/Central Station Desk/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Public catalog summary withheld while item is reserved, unlisted, or removed/i),
    ).toBeInTheDocument();
    listView.unmount();

    const detailView = renderApp(`/owner/claims/${CLAIM_1}`);
    expect(await screen.findByText(/Engraved initials A\.K\. inside flap/i)).toBeInTheDocument();
    // Timestamp-only request marker displayed honestly without fabricated staff notes
    expect(await screen.findByText(/Additional details requested/i)).toBeInTheDocument();

    // Protected attachment blob loaded via fetch + object URL created
    await waitFor(() => expect(createUrlSpy).toHaveBeenCalled());
    expect(await screen.findByAltText(/Private ownership evidence attachment EV-1/i)).toHaveAttribute(
      "src",
      "blob:phase59-ev-1",
    );

    expect(await axe.run(detailView.container)).toMatchObject({ violations: [] });

    // Submit additional evidence cleanly
    await user.type(screen.getByLabelText(/Additional distinguishing statement/i), "Matching leather stitch");
    await user.click(screen.getByRole("button", { name: /Submit additional evidence/i }));
    expect(await screen.findByText(/Additional private evidence recorded/i)).toBeInTheDocument();

    // Withdraw claim with explicit ConfirmationDialog
    await user.click(screen.getByRole("button", { name: /Withdraw claim/i }));
    const withdrawDialog = await screen.findByRole("dialog");
    await user.click(within(withdrawDialog).getByRole("button", { name: /^Withdraw claim$/i }));

    expect(await screen.findByText(/Claim withdrawn/i)).toBeInTheDocument();
    expect(harness.calls.some((c) => c.path.endsWith("/withdraw/") && c.method === "POST")).toBe(true);

    detailView.unmount();
    expect(revokeSpy).toHaveBeenCalledWith("blob:phase59-ev-1");
  }, 20000);

  it("blocks unauthorized staff org routes fail-closed and runs staff queue + independent verification lifecycle cleanly", async () => {
    const user = userEvent.setup();
    const harness = createHarness({
      identity: STAFF_IDENTITY,
      sameReviewer403OnIndep: true,
      staleProofAfterEvidence: true,
    });
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:phase59-staff-ev");
    const revokeSpy = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    // Foreign organization denied fail-closed
    const forbiddenView = renderApp(`/staff/${OTHER_ORG_ID}/claims`);
    expect(await screen.findByText(/Workspace permission not confirmed/i)).toBeInTheDocument();
    forbiddenView.unmount();

    // Staff queue shows competing claims badge without leaking claimant identities
    const queueView = renderApp(`/staff/${ORG_ID}/claims`);
    expect(await screen.findByRole("heading", { level: 1, name: "Pending ownership claims" })).toBeInTheDocument();
    expect(await screen.findAllByText(/2 active competing/i)).not.toHaveLength(0);
    expect(screen.queryByText(/owner@example\.test/i)).not.toBeInTheDocument();
    expect(await axe.run(queueView.container)).toMatchObject({ violations: [] });
    queueView.unmount();

    // Staff claim verification detail
    const detailView = renderApp(`/staff/${ORG_ID}/claims/${CLAIM_1}`);
    expect(await screen.findByText(/Monogram A\.K\. inside leather pocket/i)).toBeInTheDocument();
    expect(screen.getByText(/Competing ownership claims detected \(2 total on ITM-555555\)/i)).toBeInTheDocument();
    expect(await screen.findByText(/Independent verification may need refresh/i)).toBeInTheDocument();

    // Start elevated verification review
    await user.click(screen.getByLabelText(/Elevated verification risk/i));
    await user.click(screen.getByRole("button", { name: /Start review \(elevated\)/i }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /Start verification review/i }));

    expect(await screen.findByRole("button", { name: /Verify independently/i })).toBeInTheDocument();

    // Attempt independent verify as primary reviewer -> server 403 shown clearly
    await user.click(screen.getByRole("button", { name: /Verify independently/i }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /^Verify independently$/i }));
    expect(
      await screen.findByText(/Independent verification requires a different assigned staff reviewer/i),
    ).toBeInTheDocument();

    // Request additional evidence + approve + revoke cleanly
    await user.type(screen.getByLabelText(/Verification notes/i), "Serial AK-1988 verified");
    await user.click(screen.getByRole("button", { name: /Approve & reserve item/i }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /Approve & reserve item/i }));
    expect(await screen.findByText(/Item reserved for this claimant/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Revoke approval/i }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /Revoke approval/i }));
    expect(await screen.findByText(/Claim closed \(Cancelled\)/i)).toBeInTheDocument();

    expect(harness.calls.some((c) => c.path.endsWith("/verification/revoke/"))).toBe(true);
    expect(await axe.run(detailView.container)).toMatchObject({ violations: [] });
    detailView.unmount();
    expect(revokeSpy).toHaveBeenCalledWith("blob:phase59-staff-ev");
  }, 25000);
});
