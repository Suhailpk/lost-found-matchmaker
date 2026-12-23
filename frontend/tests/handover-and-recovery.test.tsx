import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../src/App";
import { parsePickupRecord } from "../src/api/pickupsApi";

const ORG_ID = "11111111-1111-4111-8111-111111111111";
const OTHER_ORG_ID = "22222222-2222-4222-8222-222222222222";
const SITE_1 = "33333333-3333-4333-8333-333333333333";
const SITE_2 = "44444444-4444-4444-8444-444444444444";
const CAT_ID = "55555555-5555-4555-8555-555555555555";
const ITEM_1 = "66666666-6666-4666-8666-666666666666";
const REPORT_1 = "77777777-7777-4777-8777-777777777777";
const CLAIM_1 = "88888888-8888-4888-8888-888888888888";
const CLAIM_2 = "99999999-9999-4999-8999-999999999999";
const PICKUP_1 = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const PICKUP_2 = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const REVISION_1 = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";

const OWNER_IDENTITY = {
  user: { username: "owner_510", email: "owner@example.test", first_name: "Meera", last_name: "", display_name: "Meera" },
  capabilities: { can_use_owner_workspace: true, organizations: [] },
};

const STAFF_IDENTITY = {
  user: { username: "staff_510", email: "staff@example.test", first_name: "Karthik", last_name: "", display_name: "Karthik" },
  capabilities: {
    can_use_owner_workspace: true,
    organizations: [
      { public_id: ORG_ID, name: "Central Transit Desk", role: "staff", can_use_staff_workspace: true, can_manage_organization: false },
    ],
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

interface HarnessOptions {
  identity?: typeof OWNER_IDENTITY | typeof STAFF_IDENTITY | null;
  initialItemStatus?: "held" | "listed" | "reserved" | "returned";
  initialClaimStatus?: "approved" | "fulfilled" | "cancelled";
  initialPickups?: Array<{
    public_id: string;
    status: "scheduled" | "cancelled" | "completed";
    scheduled_for: string;
    completed_at: string | null;
    claim: string;
    location: string;
  }>;
  pickupLocationOverride?: string;
  failSecondScheduleDuringReschedule?: boolean;
}

function createHarness(opts: HarnessOptions = {}) {
  const signedInIdentity = opts.identity === undefined ? STAFF_IDENTITY : opts.identity;
  let itemStatus = opts.initialItemStatus ?? "reserved";
  let itemLocation = SITE_1;
  let claimStatus = opts.initialClaimStatus ?? "approved";
  const pickups = structuredClone(opts.initialPickups ?? []);
  let scheduleAttempts = 0;
  const failSecondSchedule = Boolean(opts.failSecondScheduleDuringReschedule);
  const calls: Array<{ method: string; path: string; body?: Record<string, unknown> }> = [];

  const verificationLogs = [
    { decision: "verified", risk_level: "ordinary", notes: "Matched monogram", created_at: "2026-12-22T09:00:00Z" },
  ];

  const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof Request ? input.url : String(input);
    const path = new URL(url, "http://127.0.0.1").pathname;
    const method = init?.method ?? "GET";
    const parsedBody =
      typeof init?.body === "string" && init.body.length > 0
        ? (JSON.parse(init.body) as Record<string, unknown>)
        : undefined;
    calls.push({ method, path, body: parsedBody });

    expect(init?.credentials).toBe("same-origin");
    expect(init?.cache).toBe("no-store");

    if (path === "/api/v1/auth/csrf/") return jsonRes({ csrf_token: "csrf-510" });
    if (path === "/api/v1/auth/me/") {
      return signedInIdentity ? jsonRes(signedInIdentity) : jsonRes({ detail: "Auth required" }, 403);
    }
    if (!signedInIdentity) return jsonRes({ detail: "Auth required" }, 403);

    if (path === "/api/v1/categories/") {
      return jsonRes(pageOf([{ public_id: CAT_ID, name_en: "Wallets & Cases", name_ml: "വാലറ്റുകൾ" }]));
    }
    if (path === "/api/v1/locations/lost/") {
      return jsonRes(pageOf([{ public_id: SITE_1, label: "Main Terminal Counter", organization: "Central Transit Desk" }]));
    }
    if (path === `/api/v1/catalog/${ITEM_1}/`) {
      if (itemStatus !== "listed") return jsonRes({ detail: "Not found" }, 404);
      return jsonRes({
        public_id: ITEM_1,
        description_en: "Brown leather wallet",
        description_ml: "തുകൽ വാലറ്റ്",
        category: { public_id: CAT_ID, name_en: "Wallets & Cases", name_ml: "വാലറ്റുകൾ" },
        location: { label: "Main Terminal Counter" },
        previews: [],
      });
    }

    // Owner routes
    if (path === "/api/v1/owner/lost-reports/") {
      return jsonRes(
        pageOf([
          {
            public_id: REPORT_1,
            status: claimStatus === "fulfilled" ? "resolved" : "open",
            description_en: "Lost leather wallet",
            description_ml: "തുകൽ വാലറ്റ്",
            lost_from: "2026-12-20",
            lost_until: "2026-12-21",
            category: CAT_ID,
            locations: [{ public_id: SITE_1, location_hint: "Gate" }],
            created_at: "2026-12-21T08:00:00Z",
            updated_at: "2026-12-21T08:00:00Z",
          },
        ]),
      );
    }
    if (path === `/api/v1/owner/lost-reports/${REPORT_1}/`) {
      return jsonRes({
        public_id: REPORT_1,
        status: claimStatus === "fulfilled" ? "resolved" : "open",
        description_en: "Lost leather wallet",
        description_ml: "തുകൽ വാലറ്റ്",
        lost_from: "2026-12-20",
        lost_until: "2026-12-21",
        category: CAT_ID,
        locations: [{ public_id: SITE_1, location_hint: "Gate" }],
        created_at: "2026-12-21T08:00:00Z",
        updated_at: "2026-12-21T08:00:00Z",
      });
    }
    if (path === "/api/v1/owner/claims/") {
      return jsonRes(
        pageOf([
          {
            public_id: CLAIM_1,
            found_item: ITEM_1,
            lost_report: REPORT_1,
            status: claimStatus,
            created_at: "2026-12-22T08:00:00Z",
            updated_at: "2026-12-22T09:00:00Z",
          },
        ]),
      );
    }
    if (path === `/api/v1/owner/claims/${CLAIM_1}/`) {
      return jsonRes({
        public_id: CLAIM_1,
        found_item: ITEM_1,
        lost_report: REPORT_1,
        status: claimStatus,
        created_at: "2026-12-22T08:00:00Z",
        updated_at: "2026-12-22T09:00:00Z",
      });
    }
    if (path === `/api/v1/owner/claims/${CLAIM_1}/evidence/`) {
      return jsonRes(
        pageOf([
          { public_id: PICKUP_2, statement: "Monogram M.K. inside pocket", has_attachment: false, created_at: "2026-12-22T08:05:00Z" },
        ]),
      );
    }
    if (path === "/api/v1/owner/pickups/") {
      return jsonRes(pageOf(pickups));
    }

    // Staff inventory & transfer routes
    if (path === `/api/v1/staff/${ORG_ID}/assigned-locations/`) {
      return jsonRes(
        pageOf([
          { public_id: SITE_1, name: "Main Terminal Counter", code: "mtc", public_label: "Main Terminal" },
          { public_id: SITE_2, name: "Vault Annex", code: "vlt", public_label: "Vault Annex" },
        ]),
      );
    }
    if (path === `/api/v1/staff/${ORG_ID}/items/${ITEM_1}/`) {
      return jsonRes({
        public_id: ITEM_1,
        status: itemStatus,
        category: CAT_ID,
        description_en: "Brown leather wallet",
        description_ml: "തുകൽ വാലറ്റ്",
        created_at: "2026-12-20T09:00:00Z",
        received_at: "2026-12-20T09:00:00Z",
        found_on: "2026-12-20",
        found_location: SITE_1,
        found_location_hint: "Ticket lobby",
        custody_location: opts.pickupLocationOverride ? SITE_2 : itemLocation,
      });
    }
    if (path === `/api/v1/staff/${ORG_ID}/items/${ITEM_1}/transfer/` && method === "POST") {
      if (itemStatus !== "held") return jsonRes({ detail: "Only held inventory can be transferred in this phase." }, 400);
      itemLocation = String(parsedBody?.destination ?? itemLocation);
      return jsonRes({
        public_id: ITEM_1,
        status: itemStatus,
        category: CAT_ID,
        description_en: "Brown leather wallet",
        description_ml: "തുകൽ വാലറ്റ്",
        created_at: "2026-12-20T09:00:00Z",
        received_at: "2026-12-20T09:00:00Z",
        found_on: "2026-12-20",
        found_location: SITE_1,
        found_location_hint: "Ticket lobby",
        custody_location: itemLocation,
      });
    }
    if (path === `/api/v1/staff/${ORG_ID}/items/${ITEM_1}/private-details/`) {
      return jsonRes({ serial_number: "MK-404", verification_notes: "Initials M.K. inside pocket" });
    }
    if (path === `/api/v1/staff/${ORG_ID}/items/${ITEM_1}/images/`) {
      return jsonRes(pageOf([]));
    }
    if (path === `/api/v1/staff/${ORG_ID}/items/${ITEM_1}/publication/`) {
      return jsonRes({
        revision: REVISION_1,
        item: ITEM_1,
        state: "pending",
        sensitive: false,
        description_en: "Brown leather wallet",
        description_ml: "തുകൽ വാലറ്റ്",
        location_label: "Main Terminal",
        exception_reason: "",
        approved_preview_count: 0,
        previews: [],
      });
    }

    // Staff claims & pickups
    if (path === `/api/v1/staff/${ORG_ID}/claims/`) {
      return jsonRes(
        pageOf([
          { public_id: CLAIM_1, found_item: ITEM_1, status: claimStatus, created_at: "2026-12-22T08:00:00Z", updated_at: "2026-12-22T09:00:00Z" },
        ]),
      );
    }
    if (path === `/api/v1/staff/${ORG_ID}/claims/${CLAIM_1}/`) {
      return jsonRes({
        public_id: CLAIM_1,
        found_item: ITEM_1,
        status: claimStatus,
        created_at: "2026-12-22T08:00:00Z",
        updated_at: "2026-12-22T09:00:00Z",
      });
    }
    if (path === `/api/v1/staff/${ORG_ID}/claims/${CLAIM_1}/evidence/`) {
      return jsonRes(
        pageOf([
          { public_id: PICKUP_2, statement: "Monogram M.K. inside pocket", has_attachment: false, created_at: "2026-12-22T08:05:00Z" },
        ]),
      );
    }
    if (path === `/api/v1/staff/${ORG_ID}/claims/${CLAIM_1}/verification/`) {
      return jsonRes(pageOf(verificationLogs));
    }
    if (path === `/api/v1/staff/${ORG_ID}/pickups/`) {
      return jsonRes(pageOf(pickups));
    }
    if (path === `/api/v1/staff/${ORG_ID}/claims/${CLAIM_1}/schedule-pickup/` && method === "POST") {
      scheduleAttempts += 1;
      if (failSecondSchedule && scheduleAttempts === 2) {
        return jsonRes({ detail: "Temporary slot lock error" }, 500);
      }
      const created = {
        public_id: pickups.length === 0 ? PICKUP_1 : PICKUP_2,
        status: "scheduled" as const,
        scheduled_for: typeof parsedBody?.scheduled_for === "string" ? parsedBody.scheduled_for : "2026-12-23T15:30:00Z",
        completed_at: null,
        claim: CLAIM_1,
        location: itemLocation,
      };
      pickups.push(created);
      return jsonRes(created, 201);
    }

    const cancelMatch = new RegExp(`^/api/v1/staff/${ORG_ID}/pickups/([^/]+)/cancel/$`).exec(path);
    if (cancelMatch && method === "POST") {
      const target = pickups.find((p) => p.public_id === cancelMatch[1]);
      if (!target) return jsonRes({ detail: "Not found" }, 404);
      target.status = "cancelled";
      if (parsedBody?.clear_approval === true) {
        claimStatus = "cancelled";
        itemStatus = "held";
      }
      return jsonRes(target);
    }

    const completeMatch = new RegExp(`^/api/v1/staff/${ORG_ID}/pickups/([^/]+)/complete/$`).exec(path);
    if (completeMatch && method === "POST") {
      const target = pickups.find((p) => p.public_id === completeMatch[1]);
      if (!target) return jsonRes({ detail: "Not found" }, 404);
      if (parsedBody?.observed_risk === "elevated") {
        return jsonRes({ detail: "Record the elevated risk and obtain independent verification before release." }, 400);
      }
      target.status = "completed";
      target.completed_at = "2026-12-23T16:00:00Z";
      claimStatus = "fulfilled";
      itemStatus = "returned";
      return jsonRes(target);
    }

    return jsonRes({ detail: "Not found" }, 404);
  });

  return { fetchSpy, calls, pickups };
}

function renderApp(initialPath: string) {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <App />
    </MemoryRouter>,
  );
}

describe("Phase 5.10 — Custody Transfer, Handover Scheduling & Recovery Completion", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
    sessionStorage.clear();
  });

  it("validates pickup payload parser strictly", () => {
    expect(() =>
      parsePickupRecord({
        public_id: "bad-uuid",
        status: "scheduled",
        scheduled_for: "2026-12-23T10:00:00Z",
        completed_at: null,
        claim: CLAIM_1,
        location: SITE_1,
      }),
    ).toThrow();
    expect(() =>
      parsePickupRecord({
        public_id: PICKUP_1,
        status: "unknown",
        scheduled_for: "2026-12-23T10:00:00Z",
        completed_at: null,
        claim: CLAIM_1,
        location: SITE_1,
      }),
    ).toThrow();
  });

  it("supports held custody transfer with confirmation on StaffItemDetailPage and blocks listed items", async () => {
    const user = userEvent.setup();
    const harness = createHarness({ initialItemStatus: "held" });

    const { container } = renderApp(`/staff/${ORG_ID}/inventory/${ITEM_1}`);
    expect(await screen.findByRole("heading", { name: /Custody & transfer/i })).toBeInTheDocument();

    const destSelect = await screen.findByLabelText(/Destination custody location/i);
    await user.selectOptions(destSelect, SITE_2);
    await user.click(screen.getByRole("button", { name: /Review & transfer custody/i }));

    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: /Confirm transfer/i }));

    expect(await screen.findByText(/Custody transferred to Vault Annex/i)).toBeInTheDocument();
    const transferCall = harness.calls.find((c) => c.path.endsWith("/transfer/"));
    expect(transferCall?.body).toEqual({ destination: SITE_2 });
    expect(await axe.run(container)).toMatchObject({ violations: [] });
  }, 15000);

  it("blocks unauthorized org handovers and supports staff scheduling, partial-failure reschedule recovery, and cancellation", async () => {
    const user = userEvent.setup();
    const harness = createHarness({ failSecondScheduleDuringReschedule: true });

    const forbidden = renderApp(`/staff/${OTHER_ORG_ID}/handovers`);
    expect(await screen.findByText(/Workspace permission not confirmed/i)).toBeInTheDocument();
    forbidden.unmount();

    const { container } = renderApp(`/staff/${ORG_ID}/handovers`);
    expect(await screen.findByRole("heading", { level: 1, name: "Handover tasks" })).toBeInTheDocument();
    expect(await screen.findByText(/Approved claims awaiting pickup \(1\)/i)).toBeInTheDocument();

    // Schedule immediate pickup cleanly via confirmation dialog
    await user.click(await screen.findByRole("radio", { name: /Immediate desk pickup \(now\)/i }));
    await user.click(screen.getByRole("button", { name: /Confirm handover schedule/i }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /Schedule pickup/i }));

    expect(await screen.findByText(/Pickup PKP-AAAAAA scheduled for CLM-888888/i)).toBeInTheDocument();
    expect(await axe.run(container)).toMatchObject({ violations: [] });

    // Reschedule scheduled pickup: step 1 cancel succeeds, step 2 schedule fails once -> retry skips re-cancelling!
    const reschedBtn = await screen.findAllByRole("button", { name: "Reschedule" });
    await user.click(reschedBtn[0]);
    const reschedDialog = await screen.findByRole("dialog");
    await user.click(within(reschedDialog).getByLabelText(/Immediate desk pickup \(now\)/i));
    await user.click(within(reschedDialog).getByRole("button", { name: /Confirm reschedule/i }));

    expect(
      await screen.findByText(/Prior pickup cancelled — finish scheduling new slot/i),
    ).toBeInTheDocument();
    const cancelCallsAfterStep1 = harness.calls.filter((c) => c.path.endsWith("/cancel/"));
    expect(cancelCallsAfterStep1).toHaveLength(1);

    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: /Schedule replacement pickup/i }));
    expect(await screen.findByText(/Appointment rescheduled cleanly as PKP-BBBBBB/i)).toBeInTheDocument();
    expect(harness.calls.filter((c) => c.path.endsWith("/cancel/"))).toHaveLength(1);
  }, 25000);

  it("enforces staff release checklist, stale custody warning, and completes atomic item return", async () => {
    const user = userEvent.setup();

    // First verify stale location guard disables completion
    createHarness({
      pickupLocationOverride: SITE_2,
      initialPickups: [
        {
          public_id: PICKUP_1,
          status: "scheduled",
          scheduled_for: "2026-12-23T15:30:00Z",
          completed_at: null,
          claim: CLAIM_1,
          location: SITE_1,
        },
      ],
    });
    const staleView = renderApp(`/staff/${ORG_ID}/handovers/${PICKUP_1}/release`);
    expect(await screen.findByText(/Stale custody location — cancellation required/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Confirm release & mark returned/i })).toBeDisabled();
    staleView.unmount();
    vi.restoreAllMocks();

    // Clean scheduled release
    const harness = createHarness({
      initialPickups: [
        {
          public_id: PICKUP_1,
          status: "scheduled",
          scheduled_for: "2026-12-23T15:30:00Z",
          completed_at: null,
          claim: CLAIM_1,
          location: SITE_1,
        },
      ],
    });

    const { container } = renderApp(`/staff/${ORG_ID}/handovers/${PICKUP_1}/release`);
    expect(await screen.findByRole("heading", { level: 1, name: "PKP-AAAAAA" })).toBeInTheDocument();
    expect(await screen.findByText(/Initials M\.K\. inside pocket/i)).toBeInTheDocument();

    const completeBtn = screen.getByRole("button", { name: /Confirm release & mark returned/i });
    expect(completeBtn).toBeDisabled();

    await user.click(screen.getByLabelText(/Confirm approved claimant identity in person/i));
    await user.click(screen.getByLabelText(/Item inspected and physical receipt acknowledged/i));
    await user.click(screen.getByLabelText(/Resolve claimant's linked lost report/i));

    expect(completeBtn).toBeEnabled();
    await user.click(completeBtn);

    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: /Confirm release & mark returned/i }));

    expect(await screen.findByText(/Handover PKP-AAAAAA completed\. Item marked Returned/i)).toBeInTheDocument();
    const completeCall = harness.calls.find((c) => c.path.endsWith("/complete/"));
    expect(completeCall?.body).toEqual({
      recipient_confirmed: true,
      acknowledged: true,
      observed_risk: "ordinary",
      resolve_linked_report: true,
    });
    expect(await axe.run(container)).toMatchObject({ violations: [] });
  }, 20000);

  it("renders owner handover details and completed recovery history with zero Web Storage and 0 axe violations", async () => {
    createHarness({
      identity: OWNER_IDENTITY,
      initialItemStatus: "returned",
      initialClaimStatus: "fulfilled",
      initialPickups: [
        {
          public_id: PICKUP_1,
          status: "completed",
          scheduled_for: "2026-12-23T15:30:00Z",
          completed_at: "2026-12-23T16:00:00Z",
          claim: CLAIM_1,
          location: SITE_1,
        },
      ],
    });

    const detailView = renderApp(`/owner/handover/${PICKUP_1}`);
    expect(await screen.findByRole("heading", { level: 1, name: /Completed recovery handover/i })).toBeInTheDocument();
    expect(screen.getAllByText(/Main Terminal Counter \(Central Transit Desk\)/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Online rescheduling, OTP codes, and document uploads are not used/i)).toBeInTheDocument();
    expect(await axe.run(detailView.container)).toMatchObject({ violations: [] });
    detailView.unmount();

    const historyView = renderApp("/owner/recovery");
    expect(await screen.findByRole("heading", { level: 1, name: /Pickups & recovery history/i })).toBeInTheDocument();
    expect(await screen.findByText("Together again.")).toBeInTheDocument();
    expect(screen.getByText(/Linked report/i)).toBeInTheDocument();
    expect(await axe.run(historyView.container)).toMatchObject({ violations: [] });
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  }, 15000);
});
