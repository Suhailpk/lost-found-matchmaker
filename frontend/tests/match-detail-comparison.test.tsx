import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../src/App";

const CAT_WALLET = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const CAT_WATCH = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const LOC_LIB = "11111111-1111-4111-8111-111111111111";
const RPT_OPEN = "33333333-3333-4333-8333-333333333333";
const IMG_1 = "77777777-7777-4777-8777-777777777777";
const IMG_2 = "77777777-7777-4777-8777-777777777778";
const ITEM_1 = "88888888-8888-4888-8888-888888888888";
const ITEM_2 = "99999999-9999-4999-8999-999999999999";
const ITEM_3 = "12121212-1212-4121-8121-121212121212";
const REV_1 = "abcdefab-1111-4111-8111-abcdefabcdef";
const REV_2 = "abcdefab-2222-4222-8222-abcdefabcdef";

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
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function pageOf<T>(results: T[]) {
  return { count: results.length, next: null, previous: null, results };
}

interface CatalogRecord {
  public_id: string;
  description_en: string;
  description_ml: string;
  category: { public_id: string; name_en: string; name_ml: string };
  location: { label: string };
  previews: string[];
}

function setupServer(options?: {
  signedIn?: boolean;
  catalogResponses?: Record<string, () => Promise<Response> | Response>;
  searchResultCount?: 0 | 1 | 2 | 3;
}) {
  let signedIn = options?.signedIn ?? true;
  const requests: { url: string; method: string }[] = [];

  const defaultCatalog: Record<string, CatalogRecord> = {
    [ITEM_1]: {
      public_id: ITEM_1,
      description_en: "Brown bifold leather wallet with stitched edges",
      description_ml: "തവിട്ടു നിറമുള്ള തുകൽ വാലറ്റ്",
      category: { public_id: CAT_WALLET, name_en: "Wallets & Cases", name_ml: "വാലറ്റുകൾ" },
      location: { label: "Central Library Desk" },
      previews: [
        `/item-images/public/${REV_1}/${IMG_1}/`,
        `/item-images/public/${REV_1}/${IMG_2}/`,
      ],
    },
    [ITEM_2]: {
      public_id: ITEM_2,
      description_en: "Brass wristwatch with woven olive strap",
      description_ml: "ഒലിവ് സ്ട്രാപ്പുള്ള വാച്ച്",
      category: { public_id: CAT_WATCH, name_en: "Watches & Jewelry", name_ml: "വാച്ചുകൾ" },
      location: { label: "Central Library Desk" },
      previews: [`/item-images/public/${REV_2}/${IMG_1}/`],
    },
    [ITEM_3]: {
      public_id: ITEM_3,
      description_en: "Dark stitched wallet pouch",
      description_ml: "",
      category: { public_id: CAT_WALLET, name_en: "Wallets & Cases", name_ml: "വാലറ്റുകൾ" },
      location: { label: "Central Library Desk" },
      previews: [],
    },
  };

  const count = options?.searchResultCount ?? 3;
  const orderedIds = [ITEM_1, ITEM_2, ITEM_3].slice(0, count);

  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
    const method = init?.method ?? "GET";
    requests.push({ url, method });

    expect(init?.credentials).toBe("same-origin");
    expect(init?.cache).toBe("no-store");

    const path = new URL(url, "http://127.0.0.1").pathname;

    if (path === "/api/v1/auth/csrf/") return jsonResponse({ csrf_token: "csrf-57" });
    if (path === "/api/v1/auth/me/") {
      return signedIn ? jsonResponse(IDENTITY) : jsonResponse({ detail: "Not signed in" }, 403);
    }

    // Public catalog item endpoint is allowed to verify live state and enforces no-store.
    const catalogMatch = /^\/api\/v1\/catalog\/([^/]+)\/$/.exec(path);
    if (catalogMatch) {
      const id = catalogMatch[1];
      if (options?.catalogResponses?.[id]) {
        return options.catalogResponses[id]();
      }
      if (defaultCatalog[id]) {
        return jsonResponse(defaultCatalog[id]);
      }
      return jsonResponse({ detail: "Not found." }, 404);
    }

    if (!signedIn) return jsonResponse({ detail: "Authentication required" }, 403);

    if (path === "/api/v1/categories/") {
      return jsonResponse(
        pageOf([
          { public_id: CAT_WALLET, name_en: "Wallets & Cases", name_ml: "വാലറ്റുകൾ" },
          { public_id: CAT_WATCH, name_en: "Watches & Jewelry", name_ml: "വാച്ചുകൾ" },
        ]),
      );
    }
    if (path === "/api/v1/locations/lost/") {
      return jsonResponse(pageOf([{ public_id: LOC_LIB, label: "Central Library Desk", organization: "Demo Archive" }]));
    }
    if (path === "/api/v1/owner/lost-reports/") {
      return jsonResponse(
        pageOf([
          {
            public_id: RPT_OPEN,
            status: "open",
            description_en: "Lost my brown leather wallet near study tables",
            description_ml: "തവിട്ടു തുകൽ വാലറ്റ് നഷ്ടപ്പെട്ടു",
            created_at: "2026-12-20T08:00:00Z",
            category: CAT_WALLET,
            lost_from: "2026-12-18",
            lost_until: "2026-12-20",
            locations: [{ public_id: LOC_LIB, location_hint: "Reading hall" }],
          },
        ]),
      );
    }
    if (path === `/api/v1/owner/lost-reports/${RPT_OPEN}/images/`) {
      return jsonResponse(
        pageOf([
          {
            public_id: IMG_1,
            position: 0,
            visibility: "private",
            original: `/item-images/lost/${IMG_1}/original/`,
          },
        ]),
      );
    }
    if (path === "/api/v1/matching/search/" && method === "POST") {
      const parsedBody =
        typeof init?.body === "string"
          ? (JSON.parse(init.body) as Record<string, unknown>)
          : { mode: (init?.body as FormData).get("mode") };
      const results = orderedIds.map((id) => {
        const rec = defaultCatalog[id];
        return {
          item_id: rec.public_id,
          description_en: rec.description_en,
          description_ml: rec.description_ml,
          category: rec.category,
          location: rec.location,
          previews: rec.previews,
        };
      });
      return jsonResponse({
        status: results.length === 0 ? "no_match" : "matched",
        mode: parsedBody.mode ?? "text",
        message: results.length === 0 ? "No close match." : null,
        result_count: results.length,
        results,
        effective_filters: {
          location_ids: [LOC_LIB],
          category_id: null,
          found_from: null,
          found_until: null,
          include_unknown_dates: true,
          expanded: false,
          report_id: parsedBody.lost_report_id ?? null,
        },
        notices: [],
        requires_staff_verification: true,
        threshold_calibrated: false,
        policy_version: "4.14.0",
      });
    }

    return jsonResponse({ detail: "Unexpected" }, 404);
  });

  return {
    requests,
    expireSession: () => {
      signedIn = false;
    },
  };
}

function renderAt(path: string) {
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

describe("Phase 5.7 — Match Detail, Public Gallery & Item Comparison", () => {
  it("preserves backend order, opens live detail, navigates gallery + enlargement dialog, compares 3 candidates, returns without re-searching, and routes claim CTA explicitly", async () => {
    const server = setupServer({ searchResultCount: 3 });
    const createSpy = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:phase57-photo");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const user = userEvent.setup({ applyAccept: false });

    const { container } = renderAt("/search?mode=combined");
    expect(await screen.findByRole("heading", { name: "Search recovered belongings" })).toBeInTheDocument();

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(fileInput, new File(["png"], "wallet.png", { type: "image/png" }));
    await user.type(screen.getByLabelText(/Description/i), "Brown wallet near library");
    await user.click(screen.getByRole("checkbox", { name: /Central Library Desk/i }));
    await user.click(screen.getByRole("button", { name: "Run combined search" }));

    expect(await screen.findByText("3 POSSIBLE MATCHES")).toBeInTheDocument();
    // Exact backend rank order preserved in cards & toolbar.
    const resultsRegion = screen.getByRole("heading", { name: "Possible matches in custody" }).closest("section")!;
    const cards = resultsRegion.querySelectorAll("article");
    expect(cards[0]?.textContent).toContain("ITM-888888");
    expect(cards[1]?.textContent).toContain("ITM-999999");
    expect(cards[2]?.textContent).toContain("ITM-121212");

    // Toggle inline comparison on /search.
    await user.click(screen.getByRole("button", { name: /Compare candidates \(3 selected\)/i }));
    expect(await screen.findByRole("heading", { name: "Compare returned candidates" })).toBeInTheDocument();

    // Navigate to Item 1 match detail via Inspect & claim.
    const inspectLinks = screen.getAllByRole("link", { name: /Inspect & claim/i });
    await user.click(inspectLinks[0]);

    expect(await screen.findByRole("heading", { name: "Compare recovered item with your query" })).toBeInTheDocument();
    expect(screen.getByText(/Brown wallet near library/)).toBeInTheDocument();
    expect(createSpy).toHaveBeenCalled();

    // Live catalog endpoint queried explicitly on navigation.
    expect(server.requests.filter((r) => r.url === `/api/v1/catalog/${ITEM_1}/`).length).toBeGreaterThanOrEqual(1);

    // Thumbnail keyboard navigation across 2 previews + accessible enlargement Dialog.
    const thumb2 = screen.getByRole("button", { name: "Show public preview 2 of 2" });
    await user.click(thumb2);
    expect(thumb2).toHaveAttribute("aria-pressed", "true");
    await user.keyboard("{Home}");
    expect(screen.getByRole("button", { name: "Show public preview 1 of 2" })).toHaveAttribute("aria-pressed", "true");

    await user.click(screen.getByRole("button", { name: /Enlarge public archive preview 1/i }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next public preview" }));
    expect(screen.getByText("Public archive preview (2 of 2)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close preview" }));

    // Deselect candidate #3 in comparison panel.
    const cmpCheckbox3 = screen.getByRole("checkbox", { name: /Result 3 · ITM-121212/i });
    await user.click(cmpCheckbox3);
    expect(cmpCheckbox3).not.toBeChecked();

    expect(await axe.run(container)).toMatchObject({ violations: [] });

    // Return to search results without triggering another POST /matching/search/.
    const searchCountBeforeBack = server.requests.filter((r) => r.url === "/api/v1/matching/search/").length;
    expect(searchCountBeforeBack).toBe(1);
    await user.click(screen.getAllByRole("link", { name: /Back to possible matches/i })[0]);
    expect(await screen.findByText("3 POSSIBLE MATCHES")).toBeInTheDocument();
    expect(server.requests.filter((r) => r.url === "/api/v1/matching/search/")).toHaveLength(1);

    // Go back into detail and verify explicit claim entry does NOT create any POST claim request.
    await user.click(screen.getAllByRole("link", { name: /Inspect & claim/i })[0]);
    const claimLink = await screen.findByRole("link", { name: /Start ownership claim/i });
    expect(claimLink).toHaveAttribute("href", `/owner/claims/new?item=${ITEM_1}`);
    expect(server.requests.some((r) => r.url.includes("/owner/claims/"))).toBe(false);

    await user.click(claimLink);
    expect(await screen.findByRole("heading", { name: "Submit ownership claim" })).toBeInTheDocument();
    expect((await screen.findAllByText(/ITM-888888/i)).length).toBeGreaterThanOrEqual(1);
    expect(await screen.findByRole("heading", { name: "Distinguishing evidence" })).toBeInTheDocument();
    expect(server.requests.some((r) => r.method === "POST" && r.url.includes("/owner/claims/"))).toBe(false);
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  }, 30000);

  it("handles direct refresh without search context, saved-report comparison, missing/revoked image fallback, and malformed/404 unavailable items", async () => {
    let return404ForItem1 = false;
    const server = setupServer({
      searchResultCount: 1,
      catalogResponses: {
        [ITEM_1]: () =>
          return404ForItem1
            ? jsonResponse({ detail: "Not found." }, 404)
            : jsonResponse({
                public_id: ITEM_1,
                description_en: "Brown bifold leather wallet with stitched edges",
                description_ml: "തവിട്ടു നിറമുള്ള തുകൽ വാലറ്റ്",
                category: { public_id: CAT_WALLET, name_en: "Wallets & Cases", name_ml: "വാലറ്റുകൾ" },
                location: { label: "Central Library Desk" },
                previews: [`/item-images/public/${REV_1}/${IMG_1}/`, "https://evil.example/leak.png"],
              }),
      },
    });
    const user = userEvent.setup();

    // Direct load of ITEM_1 without in-memory search session -> renders live details + unavailable comparison notice.
    const directView = renderAt(`/search/match/${ITEM_1}`);
    expect(await screen.findByRole("heading", { name: "Public recovered item details" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Comparison context unavailable" })).toBeInTheDocument();
    // Unsafe external preview filtered out (only 1 valid /item-images/public/<uuid>/<uuid>/ preview kept).
    expect(screen.getByText("Photo 1 of 1")).toBeInTheDocument();
    // Simulate revoked derivative returning image load error -> cleared immediately with warning banner + fallback.
    const imgEl = directView.container.querySelector("img") as HTMLImageElement;
    fireEvent.error(imgEl);
    expect(await screen.findByText(/Public preview image could not be loaded or was revoked/i)).toBeInTheDocument();
    expect(screen.getByText(/A public preview image could not be displayed/i)).toBeInTheDocument();
    directView.unmount();

    // Malformed UUID -> immediate unavailable view without network request or claim link.
    const reqsBeforeBadId = server.requests.length;
    const badIdView = renderAt("/search/match/not-a-valid-uuid");
    expect(await screen.findByRole("heading", { name: "This item is no longer available in the public archive." })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Start ownership claim/i })).not.toBeInTheDocument();
    expect(server.requests.filter((r) => r.url.includes("not-a-valid-uuid"))).toHaveLength(0);
    expect(server.requests.length).toBe(reqsBeforeBadId + 1); // only /api/v1/auth/me/
    expect(await axe.run(badIdView.container)).toMatchObject({ violations: [] });
    badIdView.unmount();

    // Saved report comparison -> run search from saved report, then item becomes 404 before opening detail.
    const rptView = renderAt(`/search?source=report&mode=combined&report=${RPT_OPEN}`);
    await user.click(await screen.findByRole("button", { name: "Search from saved report" }));
    expect(await screen.findByText("1 POSSIBLE MATCH")).toBeInTheDocument();

    return404ForItem1 = true;
    await user.click(screen.getByRole("link", { name: /Inspect & claim/i }));
    expect(await screen.findByRole("heading", { name: "This item is no longer available in the public archive." })).toBeInTheDocument();
    expect(screen.queryByText(/stitched edges/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Start ownership claim/i })).not.toBeInTheDocument();

    // Returning to results reflects invalidated/unavailable item without stale claim action.
    await user.click(screen.getByRole("link", { name: "Return to search results" }));
    expect(await screen.findByRole("button", { name: "No longer available" })).toBeDisabled();
    rptView.unmount();
  }, 25000);

  it("handles transient catalog 500 error, ignores stale slow responses, and requires auth on /search/match/:itemId", async () => {
    let failServer = true;
    let resolveSlow!: (res: Response) => void;
    const server = setupServer({
      catalogResponses: {
        [ITEM_1]: () =>
          failServer
            ? jsonResponse({ detail: "Temporary error" }, 500)
            : new Promise<Response>((resolve, reject) => {
                resolveSlow = resolve;
                void reject;
              }),
      },
    });

    const user = userEvent.setup();
    const view = renderAt(`/search/match/${ITEM_1}`);
    expect(await screen.findByRole("heading", { name: "Could not verify live item availability" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Start ownership claim/i })).not.toBeInTheDocument();

    // Retry switches into slow call; session expiry clears cleanly.
    failServer = false;
    await user.click(screen.getByRole("button", { name: /Try again/i }));
    expect(await screen.findByText(/Verifying live public catalog availability/i)).toBeInTheDocument();

    server.expireSession();
    await act(async () => window.dispatchEvent(new Event("focus")));
    expect(await screen.findByRole("heading", { name: /Sign in/i })).toBeInTheDocument();

    // Resolving slow response after leaving session must not render stale detail.
    await act(async () => {
      resolveSlow?.(
        jsonResponse({
          public_id: ITEM_1,
          description_en: "Ghost item",
          description_ml: "",
          category: { public_id: CAT_WALLET, name_en: "Wallets & Cases", name_ml: "" },
          location: { label: "Central Library Desk" },
          previews: [],
        }),
      );
    });
    expect(screen.queryByText("Ghost item")).not.toBeInTheDocument();
    view.unmount();
  }, 20000);
});
