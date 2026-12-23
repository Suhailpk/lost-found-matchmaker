# Phase 5.1 learning guide

Phase 5.1 turns the approved Google Stitch designs into a plan that a React developer can implement safely. There are 80 HTML designs, but they represent 40 workflows or states on desktop and mobile. The plan uses 22 route templates. The existing app stays intact while we decide what each screen can actually do.

## React architecture in simple English

A component is a small part of an interface, like a button or item card. A feature combines components and domain behavior, for example an owner claim form. A layout provides navigation and consistent spacing, and a route connects an address to the correct component. Reuse one list/detail component for desktop/mobile with CSS and adaptable table/mobile rows. Avoid duplicating code and security controls in two implementations.

TypeScript gives compile-time checking of fields, nulls, and valid status states. A frontend type for a safe item result includes the actual public ID, reviewed description, category and approximate location. It must not contain raw private verification evidence simply because the backend model has those columns. A separate type for authorized staff inventory can expose only its scoped API fields.

```ts
// Illustrative type design, not an implementation file.
type MatchState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "matched"; items: readonly PublicItem[] }
  | { status: "no_match"; message: "No close match." }
  | { status: "error"; safeMessage: string };
type PublicItem = {
  item_id: string;
  description_en: string;
  description_ml: string;
  category: { public_id: string; name_en: string; name_ml: string };
  location: { label: string };
  previews: readonly string[];
};
```

A discriminated union prevents a developer from rendering a fabricated result while waiting. Real HTTP responses still need runtime checks, because TypeScript does not inspect the server at runtime. A local loading state and a server claim status are different. A failed write refreshes the current server state rather than guessing its outcome.

## API contracts and privacy

The browser sends authenticated session cookies and CSRF header on writes. A current user/role endpoint, login/logout and registration are missing, so Phase 5.4 must establish them. Server checks decide whether a user can work at an assigned location. front-end navigation can hide an unavailable link, but a manually typed URL must still be blocked by Django. The browser sends a known public UUID, never an internal DB key. Vite forwards relative paths to the local Django server, including eventual guarded media route support.

Example claim workflow: the server suggests a public item, the user explicitly submits a claim, then adds evidence, staff review evidence and approve one claim, staff release after identity and acknowledgement checks. The AI did not verify ownership. Separate API commands can partially succeed; e.g., a claim exists even if uploading evidence fails. Retain the returned claim ID for a safe retry of evidence, avoid creating a duplicate claim. Hold/retention and audit remain server-enforced.

Query image previews can be temporary local object URLs. Revoke them when removed or replaced; do not store personal photos, query text, scores or account secrets in browser storage. The system must cope with stale public previews and inaccessible private report images without generating substitute photographs.

## Design tokens and accessibility

A token names a design value once. For example Forest Ink is #1D4035, used on primary buttons; Warm Canvas #F5F2E9 sets the background. Fraunces gives editorial headings their distinctive look, Manrope supports dense readable labels, IBM Plex Mono identifies archive metadata, and Noto Sans Malayalam covers script shapes. Use CSS variables, tested contrast and restrained radii. Burnt Terracotta is a brand accent; small text on Warm Canvas has only 3.66:1 contrast, below AA normal text. Darker existing tertiary color helps preserve visual identity and accessibility.

Responsive CSS adjusts grid/panels for width, with mobile navigation accessible and all operations reachable. The design files have missing labels and headings, so React controls must add semantics and focus. Keyboard, screen readers, reduced motion and Malayalam rendering can only be confidently validated on real implemented components.

## Interview practice

| Question | Answer |
| --- | --- |
| Why 80 designs but 22 routes? | Most pairs share behavior across devices, and loading, error and confirmation are states within the same workflow. |
| What is feature-based architecture? | Organize domain pages, API calls and state together, reuse general UI primitives across features. |
| Why use a design token? | A named single value keeps color, type and spacing consistent across components. |
| Why TypeScript and runtime checks? | Static types catch compile-time misuse; runtime checks validate data arriving across the network. |
| What is CSRF? | An attacker can cause a browser with cookies to send a request. A server-validated token on unsafe requests binds it to the legitimate session. |
| What is a protected route? | UI navigation that waits for a valid capability; it cannot grant server-side permission. |
| Why not store AI photos or results in localStorage? | It extends sensitive data lifetime and makes it available after session or authorization changes. |
| What is server state? | Data owned by backend services. Fetch and refresh it, avoid stale optimistic ownership changes. |
| What is a controlled form? | React state represents inputs and validation, native labels and server field errors remain required. |
| Why are no-match and network error separate? | No-match is a successful search with no eligible candidate above threshold. An error means the search was not completed reliably. |
| Why can AI result similarity not prove ownership? | A lookalike object can score highly. Only a human checks distinguishing evidence and approves release. |
| What is accessible contrast? | Measurable separation of foreground/background, plus focus, semantics and keyboard access. |
| What is a component integration test? | Exercise controls and mocked/ real HTTP behavior together, e.g. a server 429 disables immediate search retry. |
| Why is the final evaluation still blocked? | Only five primary physical objects of thirty planned and pilot false positives 2/4, so broad quality and production claims are unsupported. |

Next exercise: take the ordinary button, labeled field, status badge, error banner and item card in the Stitch reference. Define their variants and accessibility acceptance tests using the [design specification](DESIGN_SYSTEM_SPEC.md) before implementing anything in 5.2. Study [API matrix](API_INTEGRATION_MATRIX.md) and group the two responsive variants of the search page into one route and explicit request states. The [roadmap](FRONTEND_IMPLEMENTATION_PLAN.md) records the approved implementation order.
