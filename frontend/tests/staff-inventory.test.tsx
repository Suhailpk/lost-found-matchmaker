import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { App } from "../src/App";
import { parseStaffItem, parseStaffImage, parsePublication, fetchPreparedPreview, imageCommand } from "../src/api/staffInventoryApi";

const ORG = "11111111-1111-4111-8111-111111111111";
const SITE = "22222222-2222-4222-8222-222222222222";
const ITEM = "33333333-3333-4333-8333-333333333333";
const CATEGORY = "44444444-4444-4444-8444-444444444444";
const IMAGE = "55555555-5555-4555-8555-555555555555";
const REVISION = "66666666-6666-4666-8666-666666666666";
const identity = {
  user: { username: "test", email: "test@example.test", first_name: "Test", last_name: "", display_name: "Test" },
  capabilities: { can_use_owner_workspace: true, organizations: [{ public_id: ORG, name: "Campus Archive", role: "staff", can_use_staff_workspace: true, can_manage_organization: false }] },
};
const item = { public_id: ITEM, status: "held", category: CATEGORY, description_en: "Brown wallet", description_ml: "വാലറ്റ്",
  created_at: "2026-12-01T12:00:00Z", received_at: "2026-12-01T12:00:00Z", found_on: null, found_location: null,
  found_location_hint: "Unknown", custody_location: SITE };
const image = { public_id: IMAGE, position: 0, visibility: "private", original: `/item-images/found/${ORG}/${IMAGE}/original/`, preview: `/item-images/found/${ORG}/${IMAGE}/preview/` };
const review = { item: ITEM, revision: REVISION, state: "pending", sensitive: false, description_en: "Brown wallet", description_ml: "",
  location_label: "Library", exception_reason: "", approved_preview_count: 1, previews: [`/api/v1/staff/${ORG}/items/${ITEM}/publication/previews/${IMAGE}/`] };
const page = (rows: unknown[], count = rows.length) => ({ count, next: count > rows.length ? "?limit=25&offset=25" : null, previous: null, results: rows });
const respond = (value: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(value), { status, headers: { "Content-Type": "application/json" } });
function server(overrides?: (url: string, init: RequestInit | undefined) => Response | undefined) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    expect(init?.credentials).toBe("same-origin");
    expect(init?.cache).toBe("no-store");
    const override = overrides?.(url, init);
    if (override) return override;
    if (url.includes("/auth/me/")) return respond(identity);
    if (url.includes("/auth/csrf/")) return respond({ csrf_token: "test-mask" });
    if (url.includes("/categories/")) return respond(page([{ public_id: CATEGORY, name_en: "Wallet", name_ml: "വാലറ്റ്" }]));
    if (url.includes("/assigned-locations/")) return respond(page([{ public_id: SITE, name: "Library Desk", code: "LIB", public_label: "Library" }]));
    if (url.includes("/publication-reviews/") || url.includes("/found-reports/")) return respond(page([]));
    if (url.includes("/private-details/")) return respond({ serial_number: "synthetic-reference", verification_notes: "Private note" });
    if (url.includes("/images/")) return respond(page([image]));
    if (url.includes("/publication/")) return respond(review);
    if (url.includes(`/items/${ITEM}/`)) return respond(item);
    if (url.includes("/items/?")) return respond(page([item], 26));
    if (url.endsWith("/items/") && init?.method === "POST") return respond(item, 201);
    return respond({}, 404);
  });
}
function app(path: string) { return render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>); }

describe("Staff inventory contract", () => {
  it("rejects invalid status, foreign image URL, foreign publication preview and mismatched item", () => {
    expect(() => parseStaffItem({ ...item, status: "retired" })).toThrow();
    expect(() => parseStaffImage({ ...image, original: "https://example.invalid/photo" }, ORG)).toThrow();
    expect(() => parsePublication({ ...review, previews: ["/item-images/public/elsewhere"] }, ORG)).toThrow();
    expect(() => parsePublication(review, ORG, SITE)).toThrow();
  });
  it("uses the token from the exact authorized prepared derivative for approval", async () => {
    const fetch = server((url, init) => {
      if (url === image.preview) return new Response(new Blob(["synthetic"], { type: "image/png" }), {
        headers: { "X-Image-Preview-Token": REVISION, "Content-Type": "image/png" },
      });
      if (url.endsWith("/approve/") && init?.method === "POST") return respond(null, 204);
      return undefined;
    });
    const prepared = await fetchPreparedPreview(ORG, parseStaffImage(image, ORG));
    expect(prepared.token).toBe(REVISION);
    await imageCommand(ORG, IMAGE, "approve", undefined, prepared.token);
    const request = fetch.mock.calls.find(([url]) => String(url).endsWith("/approve/"));
    expect(JSON.parse(String(request?.[1]?.body))).toEqual({ preview_token: REVISION });
    expect(new Headers(request?.[1]?.headers).get("X-CSRFToken")).toBe("test-mask");
    await expect(fetchPreparedPreview(ORG, { ...parseStaffImage(image, ORG), preview: "/untrusted" })).rejects.toThrow();
  });
  it("receives a submitted report through the scoped decision endpoint", async () => {
    const report = { public_id: ITEM, status: "pending", description_en: "Brown wallet report", description_ml: "", category: CATEGORY,
      intake_location: SITE, created_at: item.created_at, found_on: null, found_location: null, found_location_hint: "Unknown", rejection_reason: "" };
    const fetch = server((url, init) => {
      if (url.includes("/found-reports/?")) return respond(page([report]));
      if (url.endsWith("/decision/") && init?.method === "POST") return respond(item);
      return undefined;
    });
    app(`/staff/${ORG}`);
    await screen.findByText("Brown wallet report");
    await userEvent.click(screen.getByRole("button", { name: "Receive report" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Confirm report decision" }));
    await waitFor(() => expect(fetch.mock.calls.some(([url]) => String(url).endsWith("/decision/"))).toBe(true));
    const request = fetch.mock.calls.find(([url]) => String(url).endsWith("/decision/"));
    expect(JSON.parse(String(request?.[1]?.body))).toMatchObject({ action: "accept", description_en: "Brown wallet report" });
    expect(await screen.findByRole("heading", { name: "Found item record" })).toBeInTheDocument();
  }, 15000);
  it("supports current-page filters, paging and lazy gallery", async () => {
    const fetch = server();
    app(`/staff/${ORG}/inventory`);
    await screen.findByText("Brown wallet");
    expect(screen.getByText(/26 assigned inventory records/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Search current page"), "blue");
    expect(await screen.findByText("No items on this page")).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText("Search current page"));
    await userEvent.click(screen.getByRole("button", { name: "Gallery" }));
    expect(await screen.findByRole("heading", { name: "Brown wallet" })).toBeInTheDocument();
    await waitFor(() => expect(fetch.mock.calls.some(([url]) => String(url).includes("/images/?limit=1"))).toBe(true));
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    await waitFor(() => expect(fetch.mock.calls.some(([url]) => String(url).includes("offset=25"))).toBe(true));
  }, 15000);
  it("registers a held receipt once and preserves returned item on partial upload failure", async () => {
    const fetch = server((url, init) => {
      if (url.includes("/images/") && init?.method === "POST") return respond({ detail: "Invalid file" }, 400);
      return undefined;
    });
    const user = userEvent.setup();
    app(`/staff/${ORG}/inventory/new`);
    await screen.findByLabelText("Category", { exact: false });
    await user.selectOptions(screen.getByLabelText("Category", { exact: false }), CATEGORY);
    await user.type(screen.getByLabelText("English description"), "Brown wallet");
    await user.selectOptions(screen.getByLabelText("Current custody location", { exact: false }), SITE);
    await user.upload(screen.getByLabelText("Select a private photograph", { exact: false }), new File(["synthetic"], "wallet.png", { type: "image/png" }));
    await user.click(screen.getByRole("button", { name: "Add to upload queue" }));
    await user.click(screen.getByRole("button", { name: "Register held item" }));
    expect(await screen.findByText(/photograph upload did not return a confirmed result/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open held item/ })).toHaveAttribute("href", `/staff/${ORG}/inventory/${ITEM}`);
    expect(fetch.mock.calls.filter(([url, init]) => String(url).endsWith("/items/") && init?.method === "POST")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Register held item" })).not.toBeInTheDocument();
  }, 20000);
  it("does not retry uncertain receipt creation", async () => {
    const fetch = server((url, init) => url.endsWith("/items/") && init?.method === "POST" ? respond({}, 503) : undefined);
    app(`/staff/${ORG}/inventory/new`);
    await screen.findByLabelText("Category", { exact: false });
    fireEvent.change(screen.getByLabelText("Category", { exact: false }), { target: { value: CATEGORY } });
    fireEvent.change(screen.getByLabelText("English description"), { target: { value: "Brown wallet" } });
    fireEvent.change(screen.getByLabelText("Current custody location", { exact: false }), { target: { value: SITE } });
    await userEvent.click(screen.getByRole("button", { name: "Register held item" }));
    expect(await screen.findByText(/receipt outcome is uncertain/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Register held item" })).toBeDisabled();
    expect(fetch.mock.calls.filter(([url, init]) => String(url).endsWith("/items/") && init?.method === "POST")).toHaveLength(1);
  }, 15000);
  it("shows restricted details only after scoped item read; denies foreign item", async () => {
    const fetch = server((url) => url.endsWith(`/items/${ITEM}/`) ? respond({}, 404) : undefined);
    app(`/staff/${ORG}/inventory/${ITEM}`);
    expect(await screen.findByText(/unavailable or no longer assigned/)).toBeInTheDocument();
    expect(fetch.mock.calls.some(([url]) => String(url).includes("private-details"))).toBe(false);
  });
  it("does not let ordinary staff approve sensitive reviews", async () => {
    server((url) => url.endsWith("/publication/") ? respond({ ...review, sensitive: true }) : undefined);
    app(`/staff/${ORG}/inventory/${ITEM}`);
    await screen.findByText("Independent administrator review");
    expect(screen.queryByRole("button", { name: "Approve sensitive publication" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Publish item" })).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("Serial number")).toHaveValue("synthetic-reference"));
    expect(screen.getByLabelText("Verification notes")).toHaveValue("Private note");
  });
  it("uses current review revision and re-fetches after stale decision instead of repeating it", async () => {
    const fetch = server((url, init) => url.endsWith("/publication/publish/") && init?.method === "POST" ? respond({ detail: "Fresh review required" }, 400) : undefined);
    app(`/staff/${ORG}/inventory/${ITEM}`);
    await screen.findByRole("button", { name: "Publish item" });
    await userEvent.click(screen.getByLabelText(/I have inspected the public description/));
    await userEvent.click(screen.getByRole("button", { name: "Publish item" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Confirm decision" }));
    expect(await screen.findByText(/Reload the current revision/)).toBeInTheDocument();
    const write = fetch.mock.calls.find(([url]) => String(url).endsWith("/publication/publish/"));
    expect(JSON.parse(String(write?.[1]?.body))).toEqual({ revision: REVISION, reviewed: true });
    expect(new Headers(write?.[1]?.headers).get("X-CSRFToken")).toBe("test-mask");
    await userEvent.click(screen.getByRole("button", { name: "Reload current revision" }));
    await waitFor(() => expect(fetch.mock.calls.filter(([url]) => String(url).endsWith("/publication/")).length).toBeGreaterThan(1));
  }, 15000);
});
