# Phase 5.10 Learning Guide — Custody, Handover & Atomic Recovery

This guide explains how Phase 5.10 connects the final physical steps of returning a found item to its verified owner, why each safeguard matters, and how frontend flows stay synchronized with atomic PostgreSQL transactions.

---

## 1. Why Custody & Release Are Split Into Strict Steps

Before Phase 5.10, a staff member could verify a claim and mark an item `reserved`, leaving the physical handover undone. Phase 5.10 separates three distinct operational concepts:

1. **Internal Custody Transfer (`held` only):** Moves an unclaimed item between authorized active locations inside one organization (`Terminal A Counter -> Vault Annex B`). Once listed, reserved, or returned, transfers are locked so public listings or scheduled pickup desks cannot silently disagree with where the item physically sits.
2. **Pickup Appointment Scheduling (`scheduled` / `cancelled` / `completed`):** Books a desk handover slot only for an `approved` claim on a `reserved` item at the item's current `custody_location`.
3. **In-Person Release Verification & Atomic Return:** When the owner arrives in person, staff confirm recipient identity, verify that the item has not moved custody locations since scheduling, check whether observed release risk escalated to `elevated`, and atomically record completion.

---

## 2. How Atomic Completion Prevents Double-Handover Races

What happens if two staff members at the same custody desk accidentally click **Complete handover** at the same time?

Inside `backend/claims/handover.py`, PostgreSQL locks the `Handover`, `Claim`, and `FoundItem` rows inside a single `@transaction.atomic` block (`Handover.Status` constraints `handover_one_scheduled_per_item` and `handover_one_completed_per_item`):

- **First request succeeds (`200 OK`):** Marks `Handover -> COMPLETED`, `Claim -> FULFILLED`, competing open claims on the same item -> `EXPIRED`, `FoundItem -> RETURNED`, optionally sets an owned open `LostReport -> RESOLVED`, and inserts one `AuditLog(HANDOVER_COMPLETED)`.
- **Concurrent or repeat request sees `COMPLETED`:** Returns the existing `completed_at` timestamp **idempotently** without writing a duplicate audit log or corrupting inventory state.

Our new [test_phase510_api.py](../../backend/claims/test_phase510_api.py) concurrency test (`ThreadPoolExecutor` + `Barrier`) verifies that two simultaneous HTTP completion requests produce two `200` responses with identical timestamps and exactly **one** audit record.

---

## 3. Why `RETURNED` Items Disappear From Search

The instant `complete_handover` commits `FoundItem.Status.RETURNED`:

- `public_found_items()` excludes the item from `GET /api/v1/catalog/` (`404 Not Found` on public detail).
- `select_candidates()` in `backend/matching/candidates.py` excludes it from TF-IDF, OpenCLIP, and hybrid matching (`"No close match."` when searched again).
- Public item photographs are no longer served once the item leaves public listing, while the owner's [OwnerRecoveryHistoryPage.tsx](../../frontend/src/pages/OwnerRecoveryHistoryPage.tsx) keeps the clean non-sensitive recovery record (`PKP-...`, `CLM-...`, collection desk, and completion timestamp) under *"Together again."*

---

## 4. Rescheduling Without Losing Reservation (`clear_approval=false`)

Because the backend rejects creating a second active `scheduled` pickup while one already exists, rescheduling uses a two-step workflow in [StaffHandoversPage.tsx](../../frontend/src/features/staff/StaffHandoversPage.tsx) and [StaffHandoverReleasePage.tsx](../../frontend/src/features/staff/StaffHandoverReleasePage.tsx):

1. `POST .../pickups/{handover}/cancel/` with `{ "clear_approval": false }`: Cancels only the appointment while preserving `Claim.Status.APPROVED` and `FoundItem.Status.RESERVED`.
2. `POST .../claims/{claim}/schedule-pickup/` with `{ "scheduled_for": ... }`: Books the replacement slot.

If Step 1 succeeds and Step 2 fails due to a transient error or network interruption, the dialog remembers `rescheduleCancelledOk = true` so clicking retry runs **Step 2 only** instead of confusing the staff member with a failed duplicate `cancel` call.

---

## 5. Honest Design Boundaries Preserved

- **No Fake Security Codes or Tracking:** Because the backend does not model OTP codes, QR pickup passes, courier delivery, or internal storage bin numbers, the UI renders honest desk guidance and discloses unavailable fields rather than generating misleading mock data.
- **No Unapproved Backend Endpoints:** Single-handover views resolve targets safely via bounded pagination (`limit=100`, up to `500` records) against existing `owner/pickups/` and `staff/{org}/pickups/` lists, keeping backend authorization untouched.
