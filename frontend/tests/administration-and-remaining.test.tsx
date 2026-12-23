import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../src/App";

const ASSIGNED_ORG = "11111111-1111-4111-8111-111111111111";
const UNASSIGNED_ADMIN_ORG = "22222222-2222-4222-8222-222222222222";
const FOREIGN_ORG = "33333333-3333-4333-8333-333333333333";

function pageOf(rows: unknown[] = []) {
  return { count: rows.length, next: null, previous: null, results: rows };
}

function jsonRes(body: unknown, status = 200) {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function mockBackend({
  identity,
  meStatus = 200,
}: {
  identity: unknown | null;
  meStatus?: number;
}) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = typeof input === "string" ? input : input instanceof Request ? input.url : String(input);
    const path = new URL(url, "http://127.0.0.1").pathname;

    if (path === "/api/v1/auth/csrf/") return jsonRes({ csrf_token: "csrf-511" });
    if (path === "/api/v1/auth/me/") {
      if (meStatus >= 500) return jsonRes({ detail: "Unavailable" }, meStatus);
      return identity ? jsonRes(identity, 200) : jsonRes({ detail: "Auth required" }, 403);
    }
    if (path === "/api/health/") return jsonRes({ database: "ready", signed_in: Boolean(identity) });
    if (path.startsWith("/api/v1/")) return jsonRes(pageOf());
    return jsonRes({ detail: "Not found" }, 404);
  });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Phase 5.11 — Administration role clarity, route guards & remaining screens", () => {
  it("discloses unassigned admin location requirement and Django Admin boundary on /account and /staff", async () => {
    mockBackend({
      identity: {
        user: { username: "admin_only", email: "admin@example.test", first_name: "Meera", last_name: "Lead", display_name: "Meera Lead" },
        capabilities: {
          can_use_owner_workspace: true,
          organizations: [
            {
              public_id: ASSIGNED_ORG,
              name: "Central Transit Desk",
              role: "org_admin",
              can_use_staff_workspace: true,
              can_manage_organization: true,
            },
            {
              public_id: UNASSIGNED_ADMIN_ORG,
              name: "North Annex Trust",
              role: "org_admin",
              can_use_staff_workspace: false,
              can_manage_organization: true,
            },
          ],
        },
      },
    });

    const accountView = render(
      <MemoryRouter initialEntries={["/account"]}>
        <App />
      </MemoryRouter>,
    );

    expect(await screen.findByRole("heading", { name: "Account & profile" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open archive desk" })).toHaveAttribute("href", `/staff/${ASSIGNED_ORG}`);
    expect(screen.getByText(/Includes organization administrator publication review authority/i)).toBeInTheDocument();
    expect(screen.getByText("No active operational location assignment.")).toBeInTheDocument();
    expect(screen.getByText(/Staff archive entry requires an active operational location assignment/i)).toBeInTheDocument();
    // Never fabricates in-app admin controls for locations/memberships/exports
    expect(screen.queryByRole("button", { name: /Export inventory/i })).not.toBeInTheDocument();
    expect(await axe.run(accountView.container)).toMatchObject({ violations: [] });
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    accountView.unmount();

    const chooserView = render(
      <MemoryRouter initialEntries={["/staff"]}>
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findByRole("heading", { name: "Choose an archive desk" })).toBeInTheDocument();
    expect(screen.getByText("Central Transit Desk")).toBeInTheDocument();
    expect(screen.getByText("North Annex Trust")).toBeInTheDocument();
    expect(await axe.run(chooserView.container)).toMatchObject({ violations: [] });
  });

  it("provides verified recovery actions and clear unassigned-admin feedback on ProtectedRoute 403 and invalid org errors", async () => {
    mockBackend({
      identity: {
        user: { username: "admin_only", email: "admin@example.test", first_name: "Meera", last_name: "", display_name: "Meera" },
        capabilities: {
          can_use_owner_workspace: true,
          organizations: [
            {
              public_id: UNASSIGNED_ADMIN_ORG,
              name: "North Annex Trust",
              role: "org_admin",
              can_use_staff_workspace: false,
              can_manage_organization: true,
            },
            {
              public_id: ASSIGNED_ORG,
              name: "Central Transit Desk",
              role: "staff",
              can_use_staff_workspace: true,
              can_manage_organization: false,
            },
          ],
        },
      },
    });

    const unassignedAttempt = render(
      <MemoryRouter initialEntries={[`/staff/${UNASSIGNED_ADMIN_ORG}`]}>
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findByText("Workspace permission not confirmed")).toBeInTheDocument();
    expect(
      screen.getByText(/organization administrator membership does not yet have an active operational location assignment/i),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open owner workspace" })).toHaveAttribute("href", "/owner");
    expect(screen.getByRole("link", { name: "Choose archive desk" })).toHaveAttribute("href", "/staff");
    expect(screen.getByRole("link", { name: "Account & memberships" })).toHaveAttribute("href", "/account");
    expect(await axe.run(unassignedAttempt.container)).toMatchObject({ violations: [] });
    unassignedAttempt.unmount();

    const foreignAttempt = render(
      <MemoryRouter initialEntries={[`/staff/${FOREIGN_ORG}/claims`]}>
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findByText("Workspace permission not confirmed")).toBeInTheDocument();
    expect(screen.getByText("Your account does not have current permission for this workspace.")).toBeInTheDocument();
    foreignAttempt.unmount();

    const invalidUuidAttempt = render(
      <MemoryRouter initialEntries={["/staff/not-a-uuid/inventory"]}>
        <App />
      </MemoryRouter>,
    );
    await waitFor(() => {
      expect(screen.getByText("Invalid organization context")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Choose archive desk" })).toHaveAttribute("href", "/staff");
    });
    expect(await axe.run(invalidUuidAttempt.container)).toMatchObject({ violations: [] });
  });

  it("handles backend outage safely on ProtectedRoute without granting access and allows retry", async () => {
    const user = userEvent.setup();
    const fetchSpy = mockBackend({ identity: null, meStatus: 503 });

    const { container } = render(
      <MemoryRouter initialEntries={["/owner"]}>
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findByText("Account service unavailable")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /Owner workspace/i })).not.toBeInTheDocument();

    const callsBeforeRetry = fetchSpy.mock.calls.length;
    await user.click(screen.getByRole("button", { name: "Retry session check" }));
    expect(fetchSpy.mock.calls.length).toBeGreaterThan(callsBeforeRetry);
    expect(await axe.run(container)).toMatchObject({ violations: [] });
  });

  it("renders StaffShell verified role label and desk-switching navigation across sidebar and mobile drawer", async () => {
    const user = userEvent.setup();
    mockBackend({
      identity: {
        user: { username: "org_admin_user", email: "orgadmin@example.test", first_name: "Arjun", last_name: "", display_name: "Arjun" },
        capabilities: {
          can_use_owner_workspace: true,
          organizations: [
            {
              public_id: ASSIGNED_ORG,
              name: "Central Transit Desk",
              role: "org_admin",
              can_use_staff_workspace: true,
              can_manage_organization: true,
            },
          ],
        },
      },
    });

    const { container } = render(
      <MemoryRouter initialEntries={[`/staff/${ASSIGNED_ORG}`]}>
        <App />
      </MemoryRouter>,
    );

    const aside = await screen.findByRole("complementary", { name: "Staff Archive Sidebar" });
    expect(within(aside).getByText("Organization administrator")).toBeInTheDocument();
    expect(within(aside).getByRole("link", { name: "Switch archive desk" })).toHaveAttribute("href", "/staff");
    expect(within(aside).getByRole("link", { name: "Account & profile" })).toHaveAttribute("href", "/account");

    await user.click(screen.getByRole("button", { name: "Open staff archive navigation menu" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("link", { name: "Switch archive desk" })).toHaveAttribute("href", "/staff");
    expect(within(dialog).getByRole("link", { name: "Account & profile" })).toHaveAttribute("href", "/account");
    expect(await axe.run(container)).toMatchObject({ violations: [] });
  });

  it("renders NotFoundPage recovery links appropriately for guests vs signed-in owners with 0 axe violations", async () => {
    mockBackend({ identity: null });
    const guestNotFound = render(
      <MemoryRouter initialEntries={["/unknown-admin-panel"]}>
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findByText("We could not find that page")).toBeInTheDocument();
    const guestMain = screen.getByRole("main");
    expect(within(guestMain).getByRole("link", { name: "Return to home page" })).toHaveAttribute("href", "/");
    expect(within(guestMain).getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/sign-in");
    expect(await axe.run(guestNotFound.container)).toMatchObject({ violations: [] });
    guestNotFound.unmount();

    mockBackend({
      identity: {
        user: { username: "owner_511", email: "owner@example.test", first_name: "Dev", last_name: "", display_name: "Dev" },
        capabilities: { can_use_owner_workspace: true, organizations: [] },
      },
    });
    const signedNotFound = render(
      <MemoryRouter initialEntries={["/unknown-admin-panel"]}>
        <App />
      </MemoryRouter>,
    );
    await waitFor(() => {
      expect(screen.getByText("We could not find that page")).toBeInTheDocument();
      expect(within(screen.getByRole("main")).getByRole("link", { name: "Open owner workspace" })).toHaveAttribute(
        "href",
        "/owner",
      );
    });
    expect(await axe.run(signedNotFound.container)).toMatchObject({ violations: [] });
  });
});
