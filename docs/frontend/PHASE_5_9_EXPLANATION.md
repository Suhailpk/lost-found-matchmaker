# Phase 5.9 Explanation — Claims & Ownership Verification

This learning guide explains why **Phase 5.9 — Claims and Ownership Verification** works the way it does in **Lost & Found Matchmaker**, connecting React UI choices directly to Django's security and data-integrity architecture.

---

## 1. Why AI Search Never Grants Ownership Automatically

Search and comparison (`/search`, `/search/match/:itemId`) only narrow down *public* candidates using text similarity and OpenCLIP visual features. Because those clues are visible in the public catalog, two people might recognize the same brown wallet or umbrella—or a dishonest finder could copy what is shown publicly.

Real ownership proof happens in **private**:
1. The owner describes hidden traits (serial characters, initials stamped inside a coin pocket, receipts, contents, minor dents) or uploads a private photograph on `/owner/claims/new?item=<uuid>`.
2. Assigned custody staff compare that hidden evidence against internal `ItemPrivateDetail` notes (`serial_number`, `verification_notes`) and restricted original photos on `/staff/:orgId/claims/:claimId`.
3. Only a human staff decision moves the claim to `approved` and atomically transitions the item from `listed` to `reserved`.

---

## 2. Two-Step Claim Creation & Partial-Success Safety

In `backend/claims/api.py`, creating a claim and attaching initial evidence are intentionally two separate endpoints:
- `POST /api/v1/owner/claims/` creates the `Claim` row (`submitted`), optionally linked to one of your unredacted `LostReport` records.
- `POST /api/v1/owner/claims/{claim_id}/evidence/` uploads text (`statement`) and/or a private JPEG/PNG `source` file (`ClaimEvidence`).

If a slow or flaky connection fails *after* step 1 succeeds:
- `OwnerClaimNewPage` keeps the created `createdClaim` UUID in React state.
- Retrying submits **only** `POST .../evidence/` rather than repeating `POST /owner/claims/` (which would otherwise fail with `duplicate_active_claim`).
- If step 1 itself times out without a clean HTTP status, the client queries `GET /api/v1/owner/claims/` to check whether an active claim already exists for that item before creating a duplicate.

---

## 3. Binary Attachment Delivery (`octet-stream` + `nosniff`)

Notice how Django serves private claim attachments (`owner_attachment` and `staff_attachment` in `backend/claims/api.py`):
- `Content-Type: application/octet-stream`
- `Content-Disposition: attachment; filename="evidence"`
- `X-Content-Type-Options: nosniff`

Why not put `<img src="/api/v1/owner/claims/.../attachment/">` directly in React? Because `nosniff` + `application/octet-stream` prevents the browser from sniffing content as an image inline, protecting users against crafted uploads being executed inside the app origin.

Instead, [claimsApi.ts](../../frontend/src/api/claimsApi.ts) and [EvidenceAttachmentViewer.tsx](../../frontend/src/features/claims/EvidenceAttachmentViewer.tsx):
1. Fetch bytes cleanly with `credentials: "same-origin"` and `cache: "no-store"`.
2. Inspect the leading **magic bytes** (`FF D8 FF` for JPEG, `89 50 4E 47 0D 0A 1A 0A` for PNG) in memory before wrapping the `ArrayBuffer` into an explicit `image/jpeg` or `image/png` `Blob`.
3. Create an ephemeral `blob:` URL (`URL.createObjectURL`) for previewing and enlarging inside an accessible modal, and immediately call `URL.revokeObjectURL` whenever the claim changes, the preview unmounts, or the session closes.

---

## 4. Privacy & Dual-Reviewer Separation of Duties (`FE-G06`)

Look closely at what Django's staff endpoints **withhold**:
- `staff_claims` returns `{ public_id, found_item, status, created_at, updated_at }`.
- There is **no** claimant username, email, phone number, display name, or linked `lost_report` UUID exposed to staff!
- Similarly, `owner_requests` (`GET /api/v1/owner/claims/{id}/requests/`) returns only `{ created_at }` timestamps—never internal staff notes.

And for **elevated-risk** claims (`VerificationRisk.ELEVATED`):
- **Primary reviewer (`staff_one`)** starts or escalates the review and cannot click **Verify independently** (`403 Forbidden`).
- **Second assigned reviewer (`staff_two`)** must inspect the evidence and record `verify-independently` *after* the latest evidence submission and evidence request. If the owner submits new evidence later, Django invalidates the previous proof and requires fresh independent verification before approval.
- Only the assigned **primary reviewer** (`staff_one`) then runs `approve`, `reject`, `request-evidence`, `escalate`, or `revoke`.

---

## 5. Concurrent Claim Competition & Atomic Item Reservation

Multiple owners can submit independent claims on the same `listed` item—each seeing only their own claim while staff see a competing-claim warning linking across sibling claim records (`CLM-...`). When `approve_claim` runs inside a PostgreSQL row lock (`select_for_update`), Django enforces the partial unique constraint `claim_one_approved_per_item` so at most one claim wins and transitions the item to `reserved` (`200` vs `400` under simultaneous HTTP approvals). Pickup scheduling and physical handover are reserved for **Phase 5.10**.
