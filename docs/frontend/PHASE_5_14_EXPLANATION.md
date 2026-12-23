# Phase 5.14 Learning Guide — Integration, Concurrency & End-to-End Testing

## 1. The Testing Pyramid in Practice

Before Phase 5.14, Lost & Found Matchmaker had unit and component tests on both sides:

- **Unit & Component Tests (`Vitest` + `React Testing Library`):** Render individual React pages or components in a simulated browser DOM (`jsdom`), mocking HTTP calls so tests stay fast (`~2.5 min` for `96` tests).
- **Backend Service & Model Tests (`Django TestCase`):** Call Python functions or Django views inside a test transaction on PostgreSQL.

Unit tests confirm each piece behaves properly *if its assumptions about the other side are true*. **Integration and End-to-End (E2E) tests verify that those assumptions hold when everything runs together:**

1. **Multi-Actor Browser E2E ([Playwright](../../frontend/playwright.config.ts)):** Launches real Google Chrome against Vite (`:15174`) proxying API & media requests to Django (`:18002`) backed by real PostgreSQL 16 (`:55444`) and CPU OpenCLIP.
2. **Thread Concurrency Integration ([test_phase514_e2e_integration.py](../../backend/config/test_phase514_e2e_integration.py)):** Uses real OS threads (`ThreadPoolExecutor` + `threading.Barrier`) to fire two simultaneous HTTP `POST` requests against PostgreSQL `TransactionTestCase` row locks (`SELECT ... FOR UPDATE`), proving double-scheduling, race cancellations, and simultaneous custody transfers never corrupt database state.

---

## 2. Why Isolated Databases & Clean Fixtures Matter

Running automated browser tests against the persistent development database (`55432`) would pollute real demo data or risk failing on leftover records from previous runs. Instead, [run_isolated_e2e.sh](../../frontend/e2e/run_isolated_e2e.sh):

- Starts a throwaway `postgres:16` container in RAM (`--tmpfs`) on loopback port **`55444`**.
- Calls `experiments.db_safety.assert_disposable_test_database()` before touching a single table, refusing to run if host/port/database ever look like persistent storage.
- Allocates temporary folders under `/tmp/` for uploaded item images, claim evidence, ephemeral OpenCLIP query images, and the `0700` local password-reset mailbox, wiping everything automatically when the script exits.

---

## 3. Genuine Bugs vs. Test-Mock Boundaries

Notice why real E2E tests pay for themselves:

- **Bug Caught #1 — Unsaved Form Data Destroyed on Language Toggle:** Putting the `t()` translation helper inside `useCallback` dependencies caused React to re-run page fetch effects (`setLoading(true)`) whenever the user clicked `മലയാളം` or `English`, unmounting forms mid-typing. Fixing this with `useRef(t)` across 13 components ensures switching UI language preserves form inputs and files cleanly.
- **Bug Caught #2 — Disappearing Success Banners & Stale Sub-Panels:** Calling a full-page `reload()` after custody transfer or photograph approval unmounted child panels, erasing confirmation banners. Preserving mounted panel state during in-place refreshes—and explicitly reloading sub-resource panels (`PhotographPanel`, `PublicationPanel`)—fixed both issues together.
- **Bug Caught #3 — WCAG 2.5.3 Label Mismatch in Malayalam Pagination:** `axe-core` in real Chromium caught that Malayalam button text (`"അടുത്തത്"`) was missing its exact root word inside `aria-label` (`"അടുത്ത പേജ്"`). Voice-control software relies on the visible label appearing inside the accessible name, so changing the `aria-label` to start with `"അടുത്തത് (അടുത്ത പേജ്)"` fixed the violation.

At the same time, **explicit mocking is still documented honestly** where faults are hard to trigger reliably in normal operation: test #5 in [owner-search-and-failure.spec.ts](../../frontend/e2e/owner-search-and-failure.spec.ts) uses Playwright's `page.route()` to inject synthetic `429 Retry-After: 18` and `503` responses and delayed aborts, rather than pretending real model downtime occurred.

---

## 4. Reading the Results

All commands, counts, and boundaries verified in Phase 5.14 are recorded in [PHASE_5_14_INTEGRATION_E2E_REPORT.md](PHASE_5_14_INTEGRATION_E2E_REPORT.md) and reproducible steps live in [E2E_TESTING_GUIDE.md](E2E_TESTING_GUIDE.md).
