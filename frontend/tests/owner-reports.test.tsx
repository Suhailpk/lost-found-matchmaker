import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../src/App";
import type { LostReport, LostReportImage, OwnerClaimSummary } from "../src/api/ownerReportsApi";

const CAT_WALLET = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const CAT_WATCH = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const LOC_LIB = "11111111-1111-4111-8111-111111111111";
const LOC_GATE = "22222222-2222-4222-8222-222222222222";
const RPT_1 = "33333333-3333-4333-8333-333333333333";
const RPT_2 = "44444444-4444-4444-8444-444444444444";
const RPT_CREATED = "55555555-5555-4555-8555-555555555555";
const RPT_FOREIGN = "66666666-6666-4666-8666-666666666666";
const IMG_1 = "77777777-7777-4777-8777-777777777777";
const IMG_NEW = "88888888-8888-4888-8888-888888888888";
const CLM_1 = "99999999-9999-4999-8999-999999999999";
const FOUND_1 = "12121212-1212-4121-8121-121212121212";

const IDENTITY = {
  user: {
    username: "ananya",
    email: "ananya@example.test",
    first_name: "Ananya",
    last_name: "Nair",
    display_name: "Ananya Nair",
  },
  capabilities: {
    can_use_owner_workspace: true,
    organizations: [],
  },
};

function jsonResponse(data: unknown, status = 200) {
  return new Response(status === 204 ? null : JSON.stringify(data), {
    status,
    headers: status === 204 ? {} : { "Content-Type": "application/json" },
  });
}

function pageOf<T>(results: T[], offset = 0, limit = 100) {
  const slice = results.slice(offset, offset + limit);
  const nextOffset = offset + limit < results.length ? offset + limit : null;
  return {
    count: results.length,
    next: nextOffset === null ? null : `http://127.0.0.1/api?limit=${limit}&offset=${nextOffset}`,
    previous: null,
    results: slice,
  };
}

interface RawReport {
  public_id: string;
  status: LostReport["status"];
  description_en: string;
  description_ml: string;
  created_at: string;
  category: string;
  lost_from: string | null;
  lost_until: string | null;
  locations: { public_id: string; location_hint: string }[];
}

function setupMockBackend(options: {
  reports?: RawReport[];
  imagesByReport?: Record<string, { public_id: string; position: number; visibility: "private" | "public"; original: string }[]>;
  claims?: { public_id: string; status: string; created_at: string; updated_at: string; found_item: string; lost_report: string | null }[];
  failClaims?: boolean;
  failFirstImageUpload?: boolean;
} = {}) {
  let signedIn = true;
  const csrfToken = "owner-csrf-token";
  const reports: RawReport[] = structuredClone(options.reports ?? []);
  const imagesByReport: Record<string, { public_id: string; position: number; visibility: "private" | "public"; original: string }[]> =
    structuredClone(options.imagesByReport ?? {});
  const claims = structuredClone(options.claims ?? []);
  let failImageOnce = Boolean(options.failFirstImageUpload);

  const calls: { url: string; method: string; body?: unknown }[] = [];

  const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    let parsedBody: unknown;
    if (typeof init?.body === "string") {
      try {
        parsedBody = JSON.parse(init.body);
      } catch {
        parsedBody = init.body;
      }
    } else if (init?.body instanceof FormData) {
      parsedBody = { formData: true, sourceName: (init.body.get("source") as File | null)?.name };
    }
    calls.push({ url, method, body: parsedBody });

    expect(init?.credentials).toBe("same-origin");
    expect(init?.cache).toBe("no-store");

    const parsed = new URL(url, "http://127.0.0.1");
    const path = parsed.pathname;

    if (path === "/api/v1/auth/csrf/") return jsonResponse({ csrf_token: csrfToken });
    if (path === "/api/v1/auth/me/") {
      return signedIn ? jsonResponse(IDENTITY) : jsonResponse({ detail: "Not signed in" }, 403);
    }

    if (method !== "GET") {
      const sentCsrf = new Headers(init?.headers).get("X-CSRFToken");
      if (sentCsrf !== csrfToken) return jsonResponse({ detail: "CSRF verification failed" }, 403);
    }

    if (!signedIn) return jsonResponse({ detail: "Authentication credentials were not provided." }, 403);

    const offset = Number(parsed.searchParams.get("offset") ?? "0");
    const limit = Number(parsed.searchParams.get("limit") ?? "25");

    if (path === "/api/v1/categories/") {
      return jsonResponse(
        pageOf(
          [
            { public_id: CAT_WALLET, name_en: "Wallet", name_ml: "വാലറ്റ്" },
            { public_id: CAT_WATCH, name_en: "Watch", name_ml: "വാച്ച്" },
          ],
          offset,
          limit,
        ),
      );
    }

    if (path === "/api/v1/locations/lost/") {
      return jsonResponse(
        pageOf(
          [
            { public_id: LOC_LIB, label: "Central Library", organization: "Campus Archive" },
            { public_id: LOC_GATE, label: "North Gate", organization: "Transit Desk" },
          ],
          offset,
          limit,
        ),
      );
    }

    if (path === "/api/v1/owner/claims/") {
      if (options.failClaims) return jsonResponse({ detail: "Claims service unavailable" }, 500);
      return jsonResponse(pageOf(claims, offset, limit));
    }

    if (path === "/api/v1/owner/pickups/") {
      return jsonResponse(pageOf([], offset, limit));
    }

    if (path === "/api/v1/owner/lost-reports/") {
      if (method === "GET") return jsonResponse(pageOf(reports, offset, limit));
      if (method === "POST") {
        const body = parsedBody as Record<string, unknown>;
        const created: RawReport = {
          public_id: RPT_CREATED,
          status: "draft",
          description_en: String(body.description_en ?? ""),
          description_ml: String(body.description_ml ?? ""),
          created_at: "2026-12-20T09:30:00Z",
          category: String(body.category),
          lost_from: (body.lost_from as string | null) ?? null,
          lost_until: (body.lost_until as string | null) ?? null,
          locations: [],
        };
        reports.push(created);
        return jsonResponse(created, 201);
      }
    }

    const reportMatch = /^\/api\/v1\/owner\/lost-reports\/([^/]+)\/$/.exec(path);
    if (reportMatch) {
      const target = reports.find((r) => r.public_id === reportMatch[1]);
      if (!target) return jsonResponse({ detail: "Not found." }, 404);
      if (method === "GET") return jsonResponse(target);
      if (method === "PUT") {
        const body = parsedBody as Record<string, unknown>;
        if (target.status === "open" && target.locations.length === 0) {
          return jsonResponse({ detail: "Select an eligible location before editing this open report." }, 400);
        }
        target.category = String(body.category ?? target.category);
        target.description_en = String(body.description_en ?? "");
        target.description_ml = String(body.description_ml ?? "");
        target.lost_from = (body.lost_from as string | null) ?? null;
        target.lost_until = (body.lost_until as string | null) ?? null;
        return jsonResponse(target);
      }
    }

    const locMatch = /^\/api\/v1\/owner\/lost-reports\/([^/]+)\/locations\/([^/]+)\/$/.exec(path);
    if (locMatch) {
      const target = reports.find((r) => r.public_id === locMatch[1]);
      if (!target) return jsonResponse({ detail: "Not found." }, 404);
      const locId = locMatch[2];
      if (method === "PUT") {
        const body = (parsedBody ?? {}) as { location_hint?: string };
        const existing = target.locations.find((l) => l.public_id === locId);
        if (existing) existing.location_hint = String(body.location_hint ?? "");
        else target.locations.push({ public_id: locId, location_hint: String(body.location_hint ?? "") });
        return jsonResponse(null, 204);
      }
      if (method === "DELETE") {
        if (target.status === "open" && target.locations.length <= 1) {
          return jsonResponse({ location: "An open lost report must retain an eligible location." }, 400);
        }
        target.locations = target.locations.filter((l) => l.public_id !== locId);
        return jsonResponse(null, 204);
      }
    }

    const stateMatch = /^\/api\/v1\/owner\/lost-reports\/([^/]+)\/state\/$/.exec(path);
    if (stateMatch && method === "POST") {
      const target = reports.find((r) => r.public_id === stateMatch[1]);
      if (!target) return jsonResponse({ detail: "Not found." }, 404);
      const action = (parsedBody as { action?: string }).action;
      if (action === "open") {
        if (target.locations.length === 0) {
          return jsonResponse({ locations: "Choose at least one eligible location before opening the report." }, 400);
        }
        target.status = "open";
      } else if (action === "withdraw") {
        target.status = "withdrawn";
      } else if (action === "resolve") {
        if (target.status !== "open") return jsonResponse({ detail: "Only an open lost report can be resolved." }, 400);
        target.status = "resolved";
      }
      return jsonResponse(target);
    }

    const imagesMatch = /^\/api\/v1\/owner\/lost-reports\/([^/]+)\/images\/$/.exec(path);
    if (imagesMatch) {
      const reportId = imagesMatch[1];
      if (!reports.some((r) => r.public_id === reportId)) return jsonResponse({ detail: "Not found." }, 404);
      const imgs = (imagesByReport[reportId] ??= []);
      if (method === "GET") return jsonResponse(pageOf(imgs, offset, limit));
      if (method === "POST") {
        if (failImageOnce) {
          failImageOnce = false;
          return jsonResponse({ source: "Upload a complete JPEG or PNG image." }, 400);
        }
        const createdImg = {
          public_id: IMG_NEW,
          position: imgs.length,
          visibility: "private" as const,
          original: `/item-images/lost/${IMG_NEW}/original/`,
        };
        imgs.push(createdImg);
        return jsonResponse({ public_id: createdImg.public_id, position: createdImg.position, visibility: "private" }, 201);
      }
    }

    const deleteImageMatch = /^\/api\/v1\/owner\/lost-reports\/([^/]+)\/images\/([^/]+)\/$/.exec(path);
    if (deleteImageMatch && method === "DELETE") {
      const [, reportId, imgId] = deleteImageMatch;
      const imgs = imagesByReport[reportId] ?? [];
      const next = imgs.filter((i) => i.public_id !== imgId);
      if (next.length === imgs.length) return jsonResponse({ detail: "Not found." }, 404);
      imagesByReport[reportId] = next;
      return jsonResponse(null, 204);
    }

    return jsonResponse({ detail: "Not found." }, 404);
  });

  return {
    calls,
    reports,
    fetchMock,
    expireSession: () => {
      signedIn = false;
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

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
  sessionStorage.clear();
});

describe("Phase 5.5 — Owner Dashboard", () => {
  it("renders welcome hero, search shortcuts, and honest empty states with 0 axe violations", async () => {
    setupMockBackend({ reports: [], claims: [] });
    const { container } = renderApp("/owner");

    expect(await screen.findByText("No lost-item reports yet")).toBeInTheDocument();
    expect(await screen.findByText("No submitted claims yet")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Search recovered archive/i })[0]).toHaveAttribute("href", "/search");
    expect(await screen.findByRole("link", { name: /Describe in English, Malayalam, or Manglish/i })).toHaveAttribute(
      "href",
      "/search?mode=text",
    );
    expect(screen.getByRole("link", { name: /Match using a transient reference photo/i })).toHaveAttribute(
      "href",
      "/search?mode=image",
    );
    expect(screen.getAllByRole("link", { name: /Report lost item/i }).length).toBeGreaterThanOrEqual(1);
    expect(await axe.run(container)).toMatchObject({ violations: [] });
  });

  it("displays real report counts, Malayalam text, claim summary, and tolerates claims endpoint errors", async () => {
    setupMockBackend({
      reports: [
        {
          public_id: RPT_1,
          status: "open",
          description_en: "Brown leather wallet",
          description_ml: "തവിട്ടു നിറമുള്ള തുകൽ വാലറ്റ്",
          created_at: "2026-12-20T08:00:00Z",
          category: CAT_WALLET,
          lost_from: "2026-12-18",
          lost_until: "2026-12-19",
          locations: [{ public_id: LOC_LIB, location_hint: "Reading hall" }],
        },
      ],
      failClaims: true,
    });
    renderApp("/owner");

    expect(await screen.findByText(/Total: 1/)).toBeInTheDocument();
    expect(screen.getByText(/തവിട്ടു നിറമുള്ള തുകൽ വാലറ്റ്/)).toBeInTheDocument();
    expect(screen.getByText("Claim activity unavailable")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Inspect" })).toHaveAttribute("href", `/owner/reports/${RPT_1}`);
  });
});

describe("Phase 5.5 — Lost Report Creation, Bilingual Input, Photo Guard & Draft Recovery", () => {
  it("validates required description, Malayalam/Manglish input, date rules, file limits, and recovers draft without duplicate POST", async () => {
    const server = setupMockBackend({ failFirstImageUpload: true });
    const revokeSpy = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const createSpy = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:preview-url");
    const user = userEvent.setup({ applyAccept: false });
    const { container } = renderApp("/owner/reports/new");
    expect(await screen.findByRole("heading", { name: "Report a lost belonging" })).toBeInTheDocument();

    // Missing category + description triggers accessible validation errors without calling POST.
    await user.click(await screen.findByRole("button", { name: /Submit lost-item report/i }));
    expect(await screen.findByText("Select a category for your lost belonging.")).toBeInTheDocument();
    expect(screen.getByText("Provide a description in English or Malayalam / Manglish.")).toBeInTheDocument();
    expect(server.calls.some((c) => c.method === "POST" && c.url.includes("lost-reports"))).toBe(false);

    // Select category and Malayalam/Manglish text.
    await user.selectOptions(screen.getByLabelText(/Category/i), CAT_WALLET);
    await user.type(
      screen.getByLabelText(/Description \(Malayalam \/ Manglish\)/i),
      "കറുത്ത ചെറിയ ബാഗ് karutha leather wallet",
    );

    // Invalid date ordering caught locally before network call.
    await user.type(screen.getByLabelText(/Earliest date lost/i), "2026-12-19");
    await user.type(screen.getByLabelText(/Latest date lost/i), "2026-12-10");
    await user.click(screen.getByRole("button", { name: /Submit lost-item report/i }));
    expect(
      await screen.findByText("The latest loss date must be on or after the earliest loss date."),
    ).toBeInTheDocument();

    await user.clear(screen.getByLabelText(/Latest date lost/i));
    await user.type(screen.getByLabelText(/Latest date lost/i), "2026-12-20");

    // Multi-organization locations + location hint.
    await user.click(screen.getByRole("checkbox", { name: /Central Library/i }));
    await user.type(
      screen.getByLabelText(/Specific place hint for Central Library/i),
      "Second floor table",
    );
    await user.click(screen.getByRole("checkbox", { name: /North Gate/i }));

    // Upload a valid JPEG file (and check invalid empty/webp rejection first).
    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const badFile = new File(["webp"], "bad.webp", { type: "image/webp" });
    await user.upload(fileInput, badFile);
    expect(await screen.findByText(/Unsupported file type/i)).toBeInTheDocument();

    const validPhoto = new File(["jpeg-bytes"], "wallet.jpg", { type: "image/jpeg" });
    await user.upload(fileInput, validPhoto);
    expect(await screen.findByText(/Photographs queued to upload \(1\)/i)).toBeInTheDocument();
    expect(createSpy).toHaveBeenCalled();

    // First submit creates draft + syncs locations, then fails on mock image upload.
    await user.click(screen.getByRole("button", { name: /Submit lost-item report/i }));
    expect(await screen.findByText(/Draft saved — finish remaining steps/i)).toBeInTheDocument();
    expect(screen.getByText(/Your draft RPT-555555 is already saved on the server/i)).toBeInTheDocument();

    // Retry completes remaining upload and opens report WITHOUT issuing a second POST /lost-reports/!
    await user.click(screen.getByRole("button", { name: /Retry & open report/i }));
    await waitFor(() => expect(screen.getByText(/Open • Active/i)).toBeInTheDocument());
    const createCalls = server.calls.filter(
      (c) => c.method === "POST" && c.url.endsWith("/api/v1/owner/lost-reports/"),
    );
    expect(createCalls).toHaveLength(1);
    expect(revokeSpy).toHaveBeenCalled();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  }, 20000);

  it("allows saving a draft without locations and opening later after choosing one", async () => {
    const server = setupMockBackend();
    const user = userEvent.setup();
    renderApp("/owner/reports/new");

    const catSelect = await screen.findByLabelText(/Category/i);
    await user.selectOptions(catSelect, CAT_WATCH);
    await user.type(screen.getByLabelText(/Description \(English\)/i), "Silver analog watch");

    await user.click(screen.getByRole("button", { name: /Save as draft/i }));
    expect(await screen.findByText(/Location needed before opening/i)).toBeInTheDocument();
    expect(server.reports[0]?.status).toBe("draft");

    // Owner can also withdraw a draft cleanly via ConfirmationDialog.
    await user.click(screen.getByRole("button", { name: "Withdraw report" }));
    const withdrawDialog = await screen.findByRole("dialog", { name: "Withdraw this lost report?" });
    await user.click(within(withdrawDialog).getByRole("button", { name: "Withdraw report" }));
    expect(await screen.findByText("Lost report has been withdrawn.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit details" })).not.toBeInTheDocument();
  });
});

describe("Phase 5.5 — Reports List, Filtering, Pagination, Editing & Lifecycle", () => {
  it("filters reports by status tab and English/Malayalam keywords and paginates >25 items", async () => {
    const manyReports: RawReport[] = Array.from({ length: 28 }, (_, idx) => ({
      public_id: `aaaaaaaa-0000-4000-8000-${String(idx + 1).padStart(12, "0")}`,
      status: idx === 0 ? "draft" : idx === 1 ? "resolved" : "open",
      description_en: idx === 2 ? "Distinct brass watch" : `Item entry ${idx + 1}`,
      description_ml: idx === 3 ? "കറുത്ത വാലറ്റ്" : "",
      created_at: `2026-12-${String(Math.max(1, 28 - idx)).padStart(2, "0")}T10:00:00Z`,
      category: idx % 2 === 0 ? CAT_WATCH : CAT_WALLET,
      lost_from: "2026-12-10",
      lost_until: null,
      locations: idx === 0 ? [] : [{ public_id: LOC_LIB, location_hint: "" }],
    }));

    setupMockBackend({ reports: manyReports });
    const user = userEvent.setup();
    const { container } = renderApp("/owner/reports");

    expect(await screen.findByRole("heading", { name: "My lost-item reports" })).toBeInTheDocument();
    expect(await screen.findByText("Showing 1–25 of 28 entries")).toBeInTheDocument();
    expect(await axe.run(container)).toMatchObject({ violations: [] });

    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(screen.getByText("Showing 26–28 of 28 entries")).toBeInTheDocument();

    // Status tab filter
    await user.click(screen.getByRole("tab", { name: "Draft (1)" }));
    expect(screen.getByText("1 of 28 reports shown")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "All (28)" }));
    const searchBox = screen.getByRole("searchbox", { name: /Filter by keyword/i });
    await user.type(searchBox, "കറുത്ത വാലറ്റ്");
    expect(screen.getByText("1 of 28 reports shown")).toBeInTheDocument();
    expect(screen.getByText("കറുത്ത വാലറ്റ്")).toBeInTheDocument();
  }, 15000);

  it("handles 404/unauthorized report detail, edits open report locations safely, deletes image, resolves/withdraws, and clears on session expiry", async () => {
    const server = setupMockBackend({
      reports: [
        {
          public_id: RPT_1,
          status: "open",
          description_en: "Blue backpack with charger",
          description_ml: "",
          created_at: "2026-12-15T10:00:00Z",
          category: CAT_WALLET,
          lost_from: "2026-12-14",
          lost_until: "2026-12-15",
          locations: [{ public_id: LOC_LIB, location_hint: "Ground floor" }],
        },
        {
          public_id: RPT_2,
          status: "open",
          description_en: "Umbrella",
          description_ml: "",
          created_at: "2026-12-14T10:00:00Z",
          category: CAT_WATCH,
          lost_from: null,
          lost_until: null,
          locations: [{ public_id: LOC_GATE, location_hint: "" }],
        },
      ],
      imagesByReport: {
        [RPT_1]: [
          {
            public_id: IMG_1,
            position: 0,
            visibility: "private",
            original: `/item-images/lost/${IMG_1}/original/`,
          },
        ],
      },
    });

    const user = userEvent.setup();

    // Missing / foreign report UUID displays 404 error state cleanly.
    const missingView = renderApp(`/owner/reports/${RPT_FOREIGN}`);
    expect(await screen.findByText("Lost report not found")).toBeInTheDocument();
    missingView.unmount();

    // Malformed ID fails closed cleanly without network leak.
    const badIdView = renderApp("/owner/reports/not-a-uuid");
    expect(await screen.findByText("Lost report not found")).toBeInTheDocument();
    badIdView.unmount();

    // Open report detail -> verify private image URL, edit location swap + photo delete + resolve.
    const { container } = renderApp(`/owner/reports/${RPT_1}`);
    expect(await screen.findByRole("heading", { name: /Blue backpack with charger/i })).toBeInTheDocument();
    const imgEl = screen.getByAltText(/Reference photograph 1/i) as HTMLImageElement;
    expect(imgEl.getAttribute("src")).toBe(`/item-images/lost/${IMG_1}/original/`);
    expect(await axe.run(container)).toMatchObject({ violations: [] });

    await user.click(screen.getByRole("button", { name: "Edit details" }));
    // Cannot uncheck last remaining location on an open report:
    await user.click(screen.getByRole("checkbox", { name: /Central Library/i }));
    expect(
      await screen.findByText("An open lost report must keep at least one eligible location."),
    ).toBeInTheDocument();

    // Add North Gate, then uncheck Central Library so PUT happens before DELETE.
    await user.click(screen.getByRole("checkbox", { name: /North Gate/i }));
    await user.click(screen.getByRole("checkbox", { name: /Central Library/i }));

    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Lost report details saved.")).toBeInTheDocument();

    // Verify PUT location preceded DELETE location in API call order.
    const locCallIndices = server.calls
      .map((c, idx) => ({ c, idx }))
      .filter(({ c }) => c.url.includes(`/locations/`));
    expect(locCallIndices.some(({ c }) => c.method === "PUT" && c.url.includes(LOC_GATE))).toBe(true);
    const putIdx = locCallIndices.find(({ c }) => c.method === "PUT")!.idx;
    const delIdx = locCallIndices.find(({ c }) => c.method === "DELETE")!.idx;
    expect(putIdx).toBeLessThan(delIdx);

    // Delete private photo with confirmation dialog.
    await user.click(screen.getByRole("button", { name: "Remove" }));
    const photoDialog = await screen.findByRole("dialog", { name: "Remove reference photograph?" });
    await user.click(within(photoDialog).getByRole("button", { name: "Remove photograph" }));
    expect(await screen.findByText("Reference photograph removed.")).toBeInTheDocument();

    // Resolve open report.
    await user.click(screen.getByRole("button", { name: "Mark as resolved" }));
    const resolveDialog = await screen.findByRole("dialog", { name: "Mark report as resolved?" });
    await user.click(within(resolveDialog).getByRole("button", { name: "Mark as resolved" }));
    expect(await screen.findByText("Lost report marked as resolved.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit details" })).not.toBeInTheDocument();

    // Session expiration clears mounted private owner data immediately.
    server.expireSession();
    await act(async () => window.dispatchEvent(new Event("focus")));
    expect(await screen.findByText("Your session expired. Sign in again to continue.")).toBeInTheDocument();
    expect(screen.queryByText(/Blue backpack with charger/i)).not.toBeInTheDocument();
  }, 20000);
});
