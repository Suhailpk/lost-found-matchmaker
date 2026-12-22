import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { App } from "../src/App";
import { AuthProvider, useAuth } from "../src/auth/AuthContext";
import { parseIdentity } from "../src/auth/authApi";
import { safeReturnPath } from "../src/auth/safeRedirect";

const ORG = "11111111-1111-4111-8111-111111111111";
const FOREIGN = "22222222-2222-4222-8222-222222222222";
const UNASSIGNED = "33333333-3333-4333-8333-333333333333";
const fixture = {
  user: { username: "fixture", email: "fixture@example.test", first_name: "Test", last_name: "Owner", display_name: "Test Owner" },
  capabilities: { can_use_owner_workspace: true, organizations: [
    { public_id: ORG, name: "Synthetic desk", role: "staff", can_use_staff_workspace: true, can_manage_organization: false },
    { public_id: UNASSIGNED, name: "Administrative desk", role: "org_admin", can_use_staff_workspace: false, can_manage_organization: true },
  ] },
};
function response(data: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(status === 204 ? null : JSON.stringify(data), { status, headers: { "Content-Type": "application/json", ...headers } });
}
function setupServer(initiallySignedIn = false) {
  let signedIn = initiallySignedIn;
  let token = "guest-mask";
  let identity = structuredClone(fixture);
  const requests: { path: string; method: string; body?: Record<string, unknown>; token?: string }[] = [];
  const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const path = String(input).replace("/api/v1/auth/", "");
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? JSON.parse(init.body) as Record<string, unknown> : undefined;
    const headerToken = new Headers(init?.headers).get("X-CSRFToken") ?? undefined;
    requests.push({ path, method, body, token: headerToken });
    expect(init?.credentials).toBe("same-origin");
    expect(init?.cache).toBe("no-store");
    if (path === "csrf/") return response({ csrf_token: token });
    if (path === "me/") return signedIn ? response(identity) : response({ detail: "Authentication required" }, 403);
    if (headerToken !== token) return response({ detail: "CSRF failed" }, 403);
    if (path === "login/") {
      if (body?.password === "wrong") return response({ detail: "Invalid username, email or password.", code: "invalid_credentials" }, 400);
      signedIn = true; token = "rotated-mask";
      return response({ ...identity, csrf_token: token });
    }
    if (path === "register/") return response({ message: "Account created." }, 201);
    if (path === "profile/") {
      identity = { ...identity, user: { ...identity.user, first_name: String(body?.first_name), last_name: String(body?.last_name), display_name: `${body?.first_name} ${body?.last_name}` } };
      return response(identity);
    }
    if (path === "password/change/") return response({ message: "Password changed.", csrf_token: token });
    if (path === "password/reset/") return response({ message: "If an eligible account exists, recovery instructions will be sent." });
    if (path === "password/reset/confirm/") { signedIn = false; return response({ message: "Password reset." }); }
    if (path === "logout/") { signedIn = false; token = "anonymous-mask"; return response(null, 204); }
    if (String(input).startsWith("/api/v1/")) {
      return response({ count: 0, next: null, previous: null, results: [] });
    }
    return response({}, 404);
  });
  return { requests, fetchMock, expire: () => { signedIn = false; }, revoke: () => { identity.capabilities.organizations = []; } };
}
function app(path: string) {
  return render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);
}
async function fillLogin(user: ReturnType<typeof userEvent.setup>, password = "local-fixture-password") {
  await user.type(screen.getByLabelText("Email or username", { exact: false }), "fixture");
  await user.type(screen.getByLabelText(/^Password/), password);
}

describe("Verified identity and redirects", () => {
  it("validates complete capability projection and staff assignment flags", () => {
    const identity = parseIdentity(fixture);
    expect(identity.capabilities.organizations[0].canUseStaffWorkspace).toBe(true);
    expect(identity.capabilities.organizations[1].canUseStaffWorkspace).toBe(false);
    expect(() => parseIdentity({ ...fixture, capabilities: { can_use_owner_workspace: true, organizations: [{ public_id: ORG, role: "staff" }] } })).toThrow();
  });

  it("rejects external, encoded, malformed and unauthorized return paths", () => {
    const identity = parseIdentity(fixture);
    for (const value of ["https://evil.example", "//evil.example", "/%2f%2fevil.example", "/owner/../staff", "/owner?password=x",
      "/owner\\evil", "/register", "/staff/bad", `/staff/${FOREIGN}`, `/staff/${UNASSIGNED}`]) {
      expect(safeReturnPath(value, identity)).toBeNull();
    }
    expect(safeReturnPath(`/staff/${ORG}/inventory`, identity)).toBe(`/staff/${ORG}/inventory`);
    expect(safeReturnPath("/owner/reports", identity)).toBe("/owner/reports");
  });
});

describe("Account workflows", () => {
  it("restores a verified session and displays account data", async () => {
    setupServer(true);
    app("/account");
    expect(await screen.findByRole("heading", { name: "Account & profile" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email address")).toHaveValue("fixture@example.test");
    expect(screen.getByLabelText("Email address")).toHaveAttribute("readonly");
    expect(screen.getByRole("link", { name: "Open archive desk" })).toHaveAttribute("href", `/staff/${ORG}`);
    expect(screen.getByText("No active operational location assignment.")).toBeInTheDocument();
  });

  it("redirects guest then signs in to the requested owner route, rotates CSRF and signs out", async () => {
    const server = setupServer();
    const user = userEvent.setup();
    app("/owner");
    await screen.findByRole("heading", { name: "Sign in to matchmaker." });
    await fillLogin(user);
    await user.click(screen.getByRole("button", { name: "Show password" }));
    expect(screen.getByLabelText(/^Password/)).toHaveAttribute("type", "text");
    await user.click(screen.getByRole("button", { name: "Hide password" }));
    await user.click(screen.getByRole("button", { name: "Sign in to matchmaker." }));
    expect(await screen.findByRole("heading", { name: /Welcome back, Test/i })).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "Account" }));
    await screen.findByRole("heading", { name: "Account & profile" });
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: /Lost something/ })).toBeInTheDocument();
    expect(server.requests.find(r => r.path === "logout/")?.token).toBe("rotated-mask");
    expect(localStorage.length).toBe(0);
  }, 15000);

  it("displays incorrect credentials and loading state without granting access", async () => {
    setupServer();
    const user = userEvent.setup();
    app("/sign-in");
    await fillLogin(user, "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in to matchmaker." }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid username, email or password.");
    expect(screen.queryByRole("heading", { name: /Welcome back/i })).not.toBeInTheDocument();
  });

  it("registers with password confirmation and no privileged role field", async () => {
    const server = setupServer();
    const user = userEvent.setup();
    app("/register");
    await user.type(screen.getByLabelText(/Username/), "test-new");
    await user.type(screen.getByLabelText(/Email address/), "new@example.test");
    await user.type(screen.getByLabelText(/^Password/), "long-fixture-password");
    await user.type(screen.getByLabelText(/^Confirm password/), "wrong");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Passwords do not match.")).toBeInTheDocument();
    expect(server.requests.some(r => r.path === "register/")).toBe(false);
    await user.clear(screen.getByLabelText(/^Confirm password/));
    await user.type(screen.getByLabelText(/^Confirm password/), "long-fixture-password");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Account created")).toBeInTheDocument();
    expect(server.requests.find(r => r.path === "register/")?.body).not.toHaveProperty("role");
    expect(screen.getByRole("link", { name: "Continue to sign in" })).toBeInTheDocument();
  });

  it("allows explicitly assigned staff and rejects foreign and unassigned organizations", async () => {
    setupServer(true);
    let view = app(`/staff/${ORG}`);
    expect(await screen.findByRole("heading", { name: "Staff desk overview" })).toBeInTheDocument();
    view.unmount();
    view = app(`/staff/${FOREIGN}`);
    expect(await screen.findByText("Workspace permission not confirmed")).toBeInTheDocument();
    view.unmount();
    app(`/staff/${UNASSIGNED}`);
    expect(await screen.findByText("Workspace permission not confirmed")).toBeInTheDocument();
  });

  it("rechecks permissions when the window regains focus", async () => {
    const server = setupServer(true);
    app(`/staff/${ORG}`);
    await screen.findByRole("heading", { name: "Staff desk overview" });
    server.revoke();
    await act(async () => window.dispatchEvent(new Event("focus")));
    expect(await screen.findByText("Workspace permission not confirmed")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Staff desk overview" })).not.toBeInTheDocument();
  });

  it("handles session expiration and offline state without granting access", async () => {
    const server = setupServer(true);
    const view = app("/owner");
    await screen.findByRole("heading", { name: /Welcome back, Test/i });
    server.expire();
    await act(async () => window.dispatchEvent(new Event("focus")));
    expect(await screen.findByText("Your session expired. Sign in again to continue.")).toBeInTheDocument();
    view.unmount();
    server.fetchMock.mockRejectedValue(new TypeError("offline"));
    app("/owner");
    expect(await screen.findByText("Account service unavailable")).toBeInTheDocument();
  });

  it("updates allowed profile fields and changes password", async () => {
    const server = setupServer(true);
    const user = userEvent.setup();
    app("/account");
    await screen.findByRole("heading", { name: "Account & profile" });
    await user.clear(screen.getByLabelText("First name"));
    await user.type(screen.getByLabelText("First name"), "Updated");
    await user.click(screen.getByRole("button", { name: "Save profile" }));
    expect(await screen.findByText("Profile saved.")).toBeInTheDocument();
    expect(server.requests.find(r => r.path === "profile/")?.body).toEqual({ first_name: "Updated", last_name: "Owner" });
    await user.type(screen.getByLabelText(/^Current password/), "current-local");
    await user.type(screen.getByLabelText(/^New password/), "new-local-password");
    await user.type(screen.getByLabelText(/^Confirm new password/), "new-local-password");
    await user.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByText("Password changed. Other sessions are invalidated.")).toBeInTheDocument();
  });

  it("requests recovery generically and consumes private fragment on reset", async () => {
    const server = setupServer();
    const user = userEvent.setup();
    const forgot = app("/forgot-password");
    await user.type(screen.getByLabelText(/Email address/), "fixture@example.test");
    await user.click(screen.getByRole("button", { name: "Request recovery link" }));
    expect(await screen.findByText(/If an eligible account exists/)).toBeInTheDocument();
    forgot.unmount();
    app("/password-reset#uid=ZHVtbXk&token=example-token");
    expect(await screen.findByRole("heading", { name: "Set a new password" })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/^New password/), "new-local-password");
    await user.type(screen.getByLabelText(/^Confirm password/), "new-local-password");
    await user.click(screen.getByRole("button", { name: "Set new password" }));
    expect(await screen.findByText("Password reset. Sign in with your new password.")).toBeInTheDocument();
    expect(server.requests.find(r => r.path === "password/reset/confirm/")?.body?.uid).toBe("ZHVtbXk");
    expect(localStorage.length).toBe(0);
  });

  it("ignores an old session response that resolves after confirmed logout", async () => {
    const server = setupServer(true);
    function Probe() {
      const auth = useAuth();
      return <><div data-testid="session">{auth.session.status}</div>
        <button onClick={() => void auth.refresh()}>Refresh</button>
        <button onClick={() => void auth.logout()}>Logout</button></>;
    }
    const user = userEvent.setup();
    render(<MemoryRouter><AuthProvider><Probe /></AuthProvider></MemoryRouter>);
    await waitFor(() => expect(screen.getByTestId("session")).toHaveTextContent("authenticated"));
    let release: (r: Response) => void = () => {};
    const previous = server.fetchMock.getMockImplementation()!;
    server.fetchMock.mockImplementation((input, init) =>
      String(input).endsWith("/me/") ? new Promise<Response>(resolve => { release = resolve; }) : previous(input, init)
    );
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    await user.click(screen.getByRole("button", { name: "Logout" }));
    await waitFor(() => expect(screen.getByTestId("session")).toHaveTextContent("guest"));
    await act(async () => release(response(fixture)));
    expect(screen.getByTestId("session")).toHaveTextContent("guest");
  });

  it("passes automated axe check on sign-in and registration form landmarks", async () => {
    setupServer();
    const sign = app("/sign-in");
    await screen.findByRole("heading", { name: "Sign in to matchmaker." });
    expect((await axe.run(sign.container)).violations).toEqual([]);
    sign.unmount();
    const register = app("/register");
    await screen.findByRole("heading", { name: "Create your account" });
    expect((await axe.run(register.container)).violations).toEqual([]);
  });
});
