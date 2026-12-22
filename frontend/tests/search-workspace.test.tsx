import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../src/App";

const CAT_WALLET = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const CAT_BAG = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const LOC_LIB = "11111111-1111-4111-8111-111111111111";
const LOC_GATE = "22222222-2222-4222-8222-222222222222";
const RPT_OPEN = "33333333-3333-4333-8333-333333333333";
const RPT_DRAFT = "44444444-4444-4444-8444-444444444444";
const RPT_TEXT_ONLY = "55555555-5555-4555-8555-555555555555";
const RPT_FOREIGN = "66666666-6666-4666-8666-666666666666";
const IMG_RPT = "77777777-7777-4777-8777-777777777777";
const ITEM_1 = "88888888-8888-4888-8888-888888888888";
const ITEM_2 = "99999999-9999-4999-8999-999999999999";
const ITEM_3 = "12121212-1212-4121-8121-121212121212";
const REV_1 = "abcdefab-1111-4111-8111-abcdefabcdef";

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

function jsonResponse(data: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(status === 204 ? null : JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

function pageOf<T>(results: T[]) {
  return { count: results.length, next: null, previous: null, results };
}

function makeCandidate(itemId: string, en: string, ml: string, withPreview = true) {
  return {
    item_id: itemId,
    description_en: en,
    description_ml: ml,
    category: { public_id: CAT_WALLET, name_en: "Wallets & Cases", name_ml: "വാലറ്റുകൾ" },
    location: { label: "Central Library Desk" },
    previews: withPreview ? [`/item-images/public/${REV_1}/${IMG_RPT}/`] : [],
  };
}

interface SearchServerOptions {
  searchHandler?: (ctx: {
    body: Record<string, unknown> | FormData;
    isFormData: boolean;
    signal?: AbortSignal | null;
  }) => Promise<Response> | Response;
}

function setupSearchServer(options: SearchServerOptions = {}) {
  let signedIn = true;
  const csrfToken = "search-csrf-token";
  const requests: { url: string; method: string; body?: unknown; isFormData: boolean }[] = [];

  const reports = [
    {
      public_id: RPT_OPEN,
      status: "open",
      description_en: "Brown bifold leather wallet",
      description_ml: "തവിട്ടു നിറമുള്ള തുകൽ വാലറ്റ്",
      created_at: "2026-12-20T08:00:00Z",
      category: CAT_WALLET,
      lost_from: "2026-12-18",
      lost_until: "2026-12-20",
      locations: [{ public_id: LOC_LIB, location_hint: "Second floor" }],
    },
    {
      public_id: RPT_TEXT_ONLY,
      status: "open",
      description_en: "Black OnePlus earbuds",
      description_ml: "",
      created_at: "2026-12-19T08:00:00Z",
      category: CAT_BAG,
      lost_from: null,
      lost_until: null,
      locations: [{ public_id: LOC_GATE, location_hint: "" }],
    },
    {
      public_id: RPT_DRAFT,
      status: "draft",
      description_en: "Unfinished draft backpack",
      description_ml: "",
      created_at: "2026-12-18T08:00:00Z",
      category: CAT_BAG,
      lost_from: null,
      lost_until: null,
      locations: [],
    },
  ];

  const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const isFormData = init?.body instanceof FormData;
    let bodyPayload: unknown;
    if (isFormData) {
      const fd = init!.body as FormData;
      const obj: Record<string, unknown> = {};
      for (const [k, v] of fd.entries()) {
        if (k in obj) {
          obj[k] = Array.isArray(obj[k]) ? [...(obj[k] as unknown[]), v] : [obj[k], v];
        } else {
          obj[k] = v;
        }
      }
      bodyPayload = obj;
    } else if (typeof init?.body === "string") {
      bodyPayload = JSON.parse(init.body);
    }

    requests.push({ url, method, body: bodyPayload, isFormData });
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
    if (!signedIn) return jsonResponse({ detail: "Authentication required" }, 403);

    if (path === "/api/v1/categories/") {
      return jsonResponse(
        pageOf([
          { public_id: CAT_WALLET, name_en: "Wallets & Cases", name_ml: "വാലറ്റുകൾ" },
          { public_id: CAT_BAG, name_en: "Bags & Backpacks", name_ml: "ബാഗുകൾ" },
        ]),
      );
    }
    if (path === "/api/v1/locations/lost/") {
      return jsonResponse(
        pageOf([
          { public_id: LOC_LIB, label: "Central Library Desk", organization: "Demo Campus Archive" },
          { public_id: LOC_GATE, label: "North Courtyard Desk", organization: "Demo Campus Archive" },
        ]),
      );
    }
    if (path === "/api/v1/owner/lost-reports/") return jsonResponse(pageOf(reports));
    if (path === `/api/v1/owner/lost-reports/${RPT_OPEN}/images/`) {
      return jsonResponse(
        pageOf([
          {
            public_id: IMG_RPT,
            position: 0,
            visibility: "private",
            original: `/item-images/lost/${IMG_RPT}/original/`,
          },
        ]),
      );
    }
    if (path.startsWith("/api/v1/owner/lost-reports/") && path.endsWith("/images/")) {
      return jsonResponse(pageOf([]));
    }
    if (path === `/api/v1/owner/lost-reports/${RPT_FOREIGN}/`) {
      return jsonResponse({ detail: "Not found." }, 404);
    }

    if (path === "/api/v1/matching/search/" && method === "POST") {
      if (options.searchHandler) {
        return options.searchHandler({
          body: isFormData ? (init!.body as FormData) : (bodyPayload as Record<string, unknown>),
          isFormData,
          signal: init?.signal,
        });
      }
      return jsonResponse({
        status: "matched",
        mode: "text",
        message: null,
        result_count: 1,
        results: [makeCandidate(ITEM_1, "Brown bifold leather wallet", "തവിട്ടു വാലറ്റ്")],
        effective_filters: {
          location_ids: [LOC_LIB],
          category_id: null,
          found_from: null,
          found_until: null,
          include_unknown_dates: true,
          expanded: false,
          report_id: null,
        },
        notices: [],
        requires_staff_verification: true,
        threshold_calibrated: false,
        policy_version: "4.14.0",
      });
    }

    return jsonResponse({ detail: "Not found" }, 404);
  });

  return {
    requests,
    fetchMock,
    expireSession: () => {
      signedIn = false;
    },
  };
}

function renderSearch(path = "/search") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
  sessionStorage.clear();
});

describe("Phase 5.6 — AI Multimodal Search Workspace", () => {
  it("supports English, Malayalam, and Manglish text search with exact payload, filters, and 0 axe violations", async () => {
    const server = setupSearchServer({
      searchHandler: ({ body }) => {
        const req = body as Record<string, unknown>;
        return jsonResponse({
          status: "matched",
          mode: req.mode,
          message: null,
          result_count: 3,
          results: [
            makeCandidate(ITEM_1, "First matched leather wallet", "ഒന്നാമത്തെ വാലറ്റ്"),
            makeCandidate(ITEM_2, "Second matched cloth bag", "രണ്ടാമത്തെ ബാഗ്", false),
            makeCandidate(ITEM_3, "Third matched dark pouch", ""),
          ],
          effective_filters: {
            location_ids: [LOC_LIB],
            category_id: CAT_WALLET,
            found_from: null,
            found_until: null,
            include_unknown_dates: true,
            expanded: false,
            report_id: null,
          },
          notices: [],
          requires_staff_verification: true,
          threshold_calibrated: false,
          policy_version: "4.14.0",
        });
      },
    });
    const user = userEvent.setup();
    const { container } = renderSearch("/search?mode=text");

    expect(await screen.findByRole("heading", { name: "Search recovered belongings" })).toBeInTheDocument();
    expect(await axe.run(container)).toMatchObject({ violations: [] });

    // Example chip fills textarea without auto-submitting.
    await user.click(screen.getByRole("button", { name: /Malayalam: കറുത്ത ചെറിയ ബാഗ്/i }));
    expect(screen.getByLabelText(/Describe what you lost/i)).toHaveValue("കറുത്ത ചെറിയ ബാഗ്");
    expect(server.requests.some((r) => r.url === "/api/v1/matching/search/")).toBe(false);

    // Requires at least one eligible location before submitting.
    await user.click(screen.getByRole("button", { name: "Search archive" }));
    expect(await screen.findByText(/Select at least one eligible custody location/i)).toBeInTheDocument();

    // Select location, category, and mixed Manglish/Malayalam query.
    await user.clear(screen.getByLabelText(/Describe what you lost/i));
    await user.type(screen.getByLabelText(/Describe what you lost/i), "karutha ചെറിയ bag wallet");
    await user.selectOptions(screen.getByLabelText(/Category/i), CAT_WALLET);
    await user.click(screen.getByRole("checkbox", { name: /Central Library Desk/i }));

    await user.click(screen.getByRole("button", { name: "Search archive" }));

    expect(await screen.findByRole("heading", { name: "Possible matches in custody" })).toBeInTheDocument();
    expect(screen.getByText("3 POSSIBLE MATCHES")).toBeInTheDocument();
    // Missing preview item falls back cleanly without crashing.
    expect(screen.getByText("Sanitized photo pending or omitted")).toBeInTheDocument();
    // Never displays raw similarity scores or confidence percentages.
    expect(document.body.textContent).not.toMatch(/%\s*(match|confidence|similarity)/i);
    // Strict public-safe projection & exact untransformed query sent via JSON.
    const searchReq = server.requests.find((r) => r.url === "/api/v1/matching/search/")!;
    expect(searchReq.isFormData).toBe(false);
    expect(searchReq.body).toEqual({
      mode: "text",
      query_text: "karutha ചെറിയ bag wallet",
      location_ids: [LOC_LIB],
      category_id: CAT_WALLET,
    });
    expect(window.location.search).not.toContain("karutha");
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  }, 20000);

  it("handles multipart photo & combined searches, upload validation, URL revocation, and exact No close match. state", async () => {
    let callCount = 0;
    const server = setupSearchServer({
      searchHandler: ({ body, isFormData }) => {
        callCount += 1;
        expect(isFormData).toBe(true);
        const fd = body as FormData;
        if (callCount === 1) {
          expect(fd.get("mode")).toBe("image");
          expect(fd.get("query_text")).toBeNull();
          return jsonResponse({
            status: "no_match",
            mode: "image",
            message: "No close match.",
            result_count: 0,
            results: [],
            effective_filters: {
              location_ids: [LOC_LIB],
              category_id: null,
              found_from: null,
              found_until: null,
              include_unknown_dates: true,
              expanded: false,
              report_id: null,
            },
            notices: [],
            requires_staff_verification: true,
            threshold_calibrated: false,
            policy_version: "4.14.0",
          });
        }
        expect(fd.get("mode")).toBe("combined");
        expect(fd.get("query_text")).toBe("Brown strap");
        return jsonResponse({
          status: "matched",
          mode: "combined",
          message: null,
          result_count: 1,
          results: [makeCandidate(ITEM_1, "Brown leather strap", "")],
          effective_filters: {
            location_ids: [LOC_LIB],
            category_id: null,
            found_from: null,
            found_until: null,
            include_unknown_dates: true,
            expanded: false,
            report_id: null,
          },
          notices: [],
          requires_staff_verification: true,
          threshold_calibrated: false,
          policy_version: "4.14.0",
        });
      },
    });

    const createSpy = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:query-photo");
    const revokeSpy = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const user = userEvent.setup({ applyAccept: false });

    const { container } = renderSearch("/search?mode=image");
    expect(await screen.findByRole("tab", { name: /Photo search/i })).toHaveAttribute("aria-selected", "true");

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(fileInput, new File(["webp"], "bad.webp", { type: "image/webp" }));
    expect(await screen.findByText(/Unsupported file type/i)).toBeInTheDocument();

    const validPhoto = new File(["png-bytes"], "watch.png", { type: "image/png" });
    await user.upload(fileInput, validPhoto);
    expect(await screen.findByText("Reference image ready")).toBeInTheDocument();
    expect(createSpy).toHaveBeenCalled();

    await user.click(screen.getByRole("checkbox", { name: /Central Library Desk/i }));
    await user.click(screen.getByRole("button", { name: "Search by photo" }));

    expect(await screen.findByRole("heading", { name: "No close match." })).toBeInTheDocument();
    expect(await axe.run(container)).toMatchObject({ violations: [] });

    // Switch to Combined tab, enter text + photo, and submit.
    await user.click(screen.getByRole("tab", { name: /Combined search/i }));
    const combinedInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(combinedInput, validPhoto);
    expect(await screen.findByText("Reference image ready")).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Description/i), "Brown strap");
    await user.click(screen.getByRole("button", { name: "Run combined search" }));

    expect(await screen.findByText("1 POSSIBLE MATCH")).toBeInTheDocument();
    expect(server.requests.filter((r) => r.url === "/api/v1/matching/search/")).toHaveLength(2);
    expect(revokeSpy).toHaveBeenCalled();
  }, 20000);

  it("handles saved-report search, non-open/text-only/foreign report rules, and explicit expansion", async () => {
    const server = setupSearchServer();
    const user = userEvent.setup();

    // Foreign report UUID displays clear 404 alert.
    const foreignView = renderSearch(`/search?source=report&report=${RPT_FOREIGN}`);
    expect(await screen.findByText(/could not be found or is unavailable under your account/i)).toBeInTheDocument();
    foreignView.unmount();

    // Draft report cannot be searched and is excluded from the open-report dropdown; text-only report disables Photo/Combined; open report works via JSON lost_report_id.
    renderSearch(`/search?source=report&report=${RPT_DRAFT}`);
    expect(await screen.findByText(/Report is not open for search/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Search from saved report" })).toBeDisabled();
    const reportSelect = screen.getByLabelText(/Choose an authorized lost-item report/i) as HTMLSelectElement;
    expect(Array.from(reportSelect.options).some((opt) => opt.value === RPT_DRAFT)).toBe(false);

    await user.selectOptions(reportSelect, RPT_TEXT_ONLY);
    expect(await screen.findByText(/No active private reference photo on this report/i)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Combined/i })).toBeDisabled();
    expect(screen.getByRole("radio", { name: /Photo only/i })).toBeDisabled();
    await waitFor(() => {
      expect(screen.getByRole("radio", { name: /Text only/i })).toBeChecked();
    });

    await user.selectOptions(screen.getByLabelText(/Choose an authorized lost-item report/i), RPT_OPEN);
    await waitFor(() => {
      expect(screen.getByRole("radio", { name: /Combined/i })).toBeEnabled();
    });
    await user.click(screen.getByRole("button", { name: "Search from saved report" }));
    expect(await screen.findByText("1 POSSIBLE MATCH")).toBeInTheDocument();

    const sent = server.requests.find((r) => r.url === "/api/v1/matching/search/")!;
    expect(sent.isFormData).toBe(false);
    expect(sent.body).toEqual({ mode: "combined", lost_report_id: RPT_OPEN });
  }, 20000);

  it("handles 429 rate-limit, 503 unavailable, malformed response, cancellation, stale response race, and session expiry cleanup", async () => {
    let scenario: "429" | "503" | "malformed" | "slow" = "429";
    let resolveSlow!: (res: Response) => void;

    const server = setupSearchServer({
      searchHandler: ({ signal }) => {
        if (scenario === "429") {
          return jsonResponse(
            { code: "search_rate_limited", detail: "Rate limit exceeded." },
            429,
            { "Retry-After": "42" },
          );
        }
        if (scenario === "503") {
          return jsonResponse({ code: "matching_unavailable", detail: "Inference offline." }, 503);
        }
        if (scenario === "malformed") {
          return jsonResponse({ unexpected: true }, 200);
        }
        return new Promise<Response>((resolve, reject) => {
          resolveSlow = resolve;
          signal?.addEventListener("abort", () => {
            reject(new DOMException("Aborted", "AbortError"));
          });
        });
      },
    });

    const user = userEvent.setup();
    renderSearch("/search?mode=text");

    await user.type(await screen.findByLabelText(/Describe what you lost/i), "Black earbuds");
    await user.click(screen.getByRole("checkbox", { name: /Central Library Desk/i }));

    // 429 shows Retry-After and does NOT auto-retry.
    await user.click(screen.getByRole("button", { name: "Search archive" }));
    expect(await screen.findByText(/Wait 42 seconds and try again/i)).toBeInTheDocument();
    expect(server.requests.filter((r) => r.url === "/api/v1/matching/search/")).toHaveLength(1);

    // 503 surfaces fallback link to file lost report.
    scenario = "503";
    await user.click(screen.getByRole("button", { name: "Search archive" }));
    expect(await screen.findByText("AI matching service unavailable")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /File a lost-item report instead/i })).toHaveAttribute(
      "href",
      "/owner/reports/new",
    );

    // Malformed server payload rejected safely.
    scenario = "malformed";
    await user.click(screen.getByRole("button", { name: "Search archive" }));
    expect(await screen.findByText(/Unexpected search result status/i)).toBeInTheDocument();

    // Slow request -> Cancel stops waiting & suppresses any late resolution.
    scenario = "slow";
    await user.click(screen.getByRole("button", { name: "Search archive" }));
    expect(await screen.findByRole("button", { name: "Cancel search" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancel search" }));
    expect(await screen.findByText(/Search cancelled in this browser/i)).toBeInTheDocument();

    // Late resolution must not resurrect results!
    await act(async () => {
      resolveSlow?.(
        jsonResponse({
          status: "matched",
          mode: "text",
          message: null,
          result_count: 1,
          results: [makeCandidate(ITEM_1, "Late ghost result", "")],
          effective_filters: {
            location_ids: [LOC_LIB],
            category_id: null,
            found_from: null,
            found_until: null,
            include_unknown_dates: true,
            expanded: false,
            report_id: null,
          },
          notices: [],
          requires_staff_verification: true,
          threshold_calibrated: false,
          policy_version: "4.14.0",
        }),
      );
    });
    expect(screen.queryByText("Late ghost result")).not.toBeInTheDocument();

    // Session expiration clears mounted private query inputs immediately.
    server.expireSession();
    await act(async () => window.dispatchEvent(new Event("focus")));
    expect(await screen.findByText("Your session expired. Sign in again to continue.")).toBeInTheDocument();
    expect(screen.queryByDisplayValue("Black earbuds")).not.toBeInTheDocument();
  }, 20000);
});
