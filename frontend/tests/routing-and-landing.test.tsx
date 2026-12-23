import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { evaluateRouteAccess, type SessionState } from "../src/auth/sessionContract";
import { DevDiagnosticsPage } from "../src/dev/DevDiagnosticsPage";
import {
  DevOwnerShellPreview,
  DevStaffShellPreview,
} from "../src/dev/DevShellPreviews";
import { AuthContext, type AuthContextValue } from "../src/auth/AuthContext";
import { AppRoutes } from "../src/routing/AppRoutes";

const SAMPLE_ORG_UUID = "11111111-1111-4111-8111-111111111111";
const OTHER_ORG_UUID = "22222222-2222-4222-8222-222222222222";

function renderRoute(path: string, session: SessionState) {
  const context: AuthContextValue = {
    session, refresh: vi.fn(), login: vi.fn(), register: vi.fn(), updateProfile: vi.fn(),
    changePassword: vi.fn(), requestReset: vi.fn(), confirmReset: vi.fn(), logout: vi.fn(),
  };
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthContext.Provider value={context}><AppRoutes session={session} /></AuthContext.Provider>
    </MemoryRouter>,
  );
}

describe("Public landing page & PublicShell", () => {
  it("renders approved landing page even when backend is unavailable, without leaking search text in URL", async () => {
    const user = userEvent.setup();
    renderRoute("/", { status: "unavailable", reason: "Backend offline" });

    expect(
      screen.getByRole("heading", {
        level: 1,
        name: /Lost something\? Let's find it together\./i,
      }),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Every lost thing deserves a way home\./i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/കറുത്ത ലെതർ വാലറ്റ്/).length).toBeGreaterThan(0);
    expect(document.body.textContent).not.toMatch(/%\s*(match|accuracy|confidence)/i);

    const searchInput = screen.getByRole("searchbox", { name: "Describe your belonging" });
    await user.type(searchInput, "my private watch serial 12345");
    await user.click(screen.getByRole("button", { name: "Sign in to search" }));

    expect(
      screen.getByRole("heading", { level: 1, name: /Sign in to matchmaker\./i }),
    ).toBeInTheDocument();
    expect(window.location.search).not.toContain("serial");
    expect(screen.queryByText(/serial 12345/i)).not.toBeInTheDocument();
  });

  it("opens and closes mobile drawer menu cleanly with Escape focus restoration", async () => {
    const user = userEvent.setup();
    renderRoute("/", { status: "guest", backendAvailable: true });

    const menuButtons = screen.getAllByRole("button", {
      name: "Open navigation menu",
    });
    const trigger = menuButtons[0];
    await user.click(trigger);

    const drawer = screen.getByRole("dialog", { name: "Navigation" });
    expect(drawer).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Mobile public navigation" })).toBeInTheDocument();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Navigation" })).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("passes axe-core WCAG checks on the public landing page and footer landmarks", async () => {
    const { container } = renderRoute("/", { status: "guest", backendAvailable: true });
    const results = await axe.run(container);
    expect(results.violations).toEqual([]);
  });
});

describe("Auth boundaries, fail-closed guards & deep routes", () => {
  it("evaluates fail-closed access rules accurately across session states", () => {
    expect(
      evaluateRouteAccess({ access: "owner", session: { status: "unknown" } }),
    ).toBe("loading");
    expect(
      evaluateRouteAccess({
        access: "owner",
        session: { status: "guest", backendAvailable: true },
      }),
    ).toBe("unauthenticated");
    expect(
      evaluateRouteAccess({
        access: "owner",
        session: { status: "authenticated_unresolved", backendAvailable: true, source: "health" },
      }),
    ).toBe("forbidden");
    expect(
      evaluateRouteAccess({
        access: "staff",
        session: { status: "authenticated_unresolved", backendAvailable: true, source: "health" },
        orgId: SAMPLE_ORG_UUID,
      }),
    ).toBe("forbidden");
    expect(
      evaluateRouteAccess({
        access: "staff",
        session: {
          status: "authenticated",
          user: { username: "fixture", email: "fixture@example.test", firstName: "", lastName: "", displayName: "Staff" },
          capabilities: {
            canUseOwnerWorkspace: true,
            organizations: [{ publicId: SAMPLE_ORG_UUID, name: "Desk", role: "staff", canUseStaffWorkspace: true, canManageOrganization: false }],
          },
        },
        orgId: "not-a-uuid",
      }),
    ).toBe("invalid_org");
  });

  it("fails closed for unknown, guest, unresolved health sessions, and invalid org UUIDs", () => {
    const { unmount } = renderRoute("/owner", { status: "unknown" });
    expect(screen.getByText(/Checking access permissions/i)).toBeInTheDocument();
    unmount();

    const guestView = renderRoute("/owner/reports/new", {
      status: "guest",
      backendAvailable: true,
    });
    expect(screen.getByText(/Sign in to open this workspace/i)).toBeInTheDocument();
    guestView.unmount();

    const unresolvedView = renderRoute(`/staff/${SAMPLE_ORG_UUID}`, {
      status: "authenticated_unresolved",
      backendAvailable: true,
      source: "health",
    });
    expect(screen.getByText(/Workspace permission not confirmed/i)).toBeInTheDocument();
    unresolvedView.unmount();

    const invalidOrgView = renderRoute("/staff/bad-org-id", {
      status: "authenticated",
      user: { username: "fixture", email: "fixture@example.test", firstName: "", lastName: "", displayName: "Archivist" },
      capabilities: {
        canUseOwnerWorkspace: true,
        organizations: [{ publicId: SAMPLE_ORG_UUID, name: "Central Desk", role: "staff", canUseStaffWorkspace: true, canManageOrganization: false }],
      },
    });
    expect(screen.getByText(/Invalid organization context/i)).toBeInTheDocument();
    invalidOrgView.unmount();
  });

  it("renders verified OwnerShell and StaffShell active deep links while blocking unauthorized orgs", () => {
    const verifiedSession: SessionState = {
      status: "authenticated",
      user: { username: "fixture", email: "fixture@example.test", firstName: "", lastName: "", displayName: "Verified Owner" },
      capabilities: {
        canUseOwnerWorkspace: true,
        organizations: [{ publicId: SAMPLE_ORG_UUID, name: "Central Desk", role: "staff", canUseStaffWorkspace: true, canManageOrganization: false }],
      },
    };

    const ownerView = renderRoute("/owner/claims", verifiedSession);
    expect(
      screen.getByRole("heading", { level: 1, name: "My ownership claims" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Claims" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    ownerView.unmount();

    const staffView = renderRoute(`/staff/${SAMPLE_ORG_UUID}/inventory`, verifiedSession);
    expect(
      screen.getByRole("heading", { level: 1, name: "Found-item catalog" }),
    ).toBeInTheDocument();
    expect(screen.getByText(SAMPLE_ORG_UUID)).toBeInTheDocument();
    staffView.unmount();

    const forbiddenStaffView = renderRoute(
      `/staff/${OTHER_ORG_UUID}/inventory`,
      verifiedSession,
    );
    expect(
      screen.getByText(/Workspace permission not confirmed/i),
    ).toBeInTheDocument();
    forbiddenStaffView.unmount();
  });

  it("renders accessible 404 NotFoundPage for unrecognized paths", () => {
    renderRoute("/nonexistent-path-abc", { status: "guest", backendAvailable: true });
    expect(
      screen.getByRole("heading", { level: 2, name: /We could not find that page/i }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Return to home page" })).toHaveAttribute(
      "href",
      "/",
    );
  });
});

describe("Dev previews & diagnostics isolation", () => {
  it("renders dev-only Owner/Staff shell previews and diagnostics cleanly with 0 axe violations", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ database: "ready", signed_in: false }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const ownerPreview = render(
      <MemoryRouter initialEntries={["/__dev/preview/owner"]}>
        <DevOwnerShellPreview />
      </MemoryRouter>,
    );
    expect(screen.getByText("Welcome back (Preview)")).toBeInTheDocument();
    expect(await axe.run(ownerPreview.container)).toMatchObject({ violations: [] });
    ownerPreview.unmount();

    const staffPreview = render(
      <MemoryRouter initialEntries={["/__dev/preview/staff"]}>
        <DevStaffShellPreview />
      </MemoryRouter>,
    );
    expect(screen.getByText("Staff archive desk (Preview)")).toBeInTheDocument();
    expect(await axe.run(staffPreview.container)).toMatchObject({ violations: [] });
    staffPreview.unmount();

    const diag = render(
      <MemoryRouter initialEntries={["/__dev/diagnostics"]}>
        <DevDiagnosticsPage />
      </MemoryRouter>,
    );
    const connectedMatches = await screen.findAllByText("Connected");
    expect(connectedMatches.length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Guest")).toBeInTheDocument();
    diag.unmount();
  });
});
