# Phase 3.11.1 — Found item publication

Intake records physical custody and creates a held item. Publication is a separate decision about what the public can see. The public catalog serves the reviewed description, public category, approximate custody label, opaque identifiers and approved derivative photographs. The intake description and exact discovery data stay in the existing private staff scope. Internal dates remain available through the existing scoped queries.

## Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Held
    Held --> PendingReview: assigned staff requests review
    PendingReview --> Listed: assigned staff publishes ordinary item
    PendingReview --> Listed: independent tenant admin approves sensitive item
    PendingReview --> Held: reject or invalidate review
    Listed --> Held: unpublish or approved preview changes
    Listed --> Reserved: approve an ownership claim
    Reserved --> Held: revoke claim approval
    Reserved --> Returned: complete handover
```

Pending review is a state of the review record. The inventory item remains `held` until publication commits. Ordinary items require a real sanitized preview previously approved by assigned staff. An independent, authorized organization administrator may approve a sensitive item without a photograph after recording a privacy or unsafe-photograph exception for the exact review revision. That exception allows zero public photographs. It does not approve an original, an unmoderated preview, or a later replacement.

The taxonomy defaults to administrator review. A trusted taxonomy maintainer can explicitly classify an ordinary category by setting `Category.publication_admin_required` to false. Treat government identity documents, passports, banking cards, phones, laptops, cash, jewellery, medical documents and other items containing personal information as sensitive under this prototype. There are no monetary thresholds. Staff can escalate sensitivity. An item's sensitivity remains sticky after escalation. No tenant-facing downgrade path is exposed. Publication sensitivity is separate from ownership verification risk.

A meaningful structured reason is required for manual withdrawal and rejection. Withdrawing ends public access and leaves custody, existing claims, verification history, evidence and dispute holds intact. Pending claims can continue to receive evidence or be reviewed under the existing workflow. Staff must republish the item before selecting a winner. An approved claim reserves the item and withdraws it from the catalog. A completed return cannot be republished.

## Permissions

| Operation | Current assigned staff | Active organization administrator |
| --- | --- | --- |
| Request publication review | Yes | Yes, with a custody assignment |
| Publish an ordinary item | Yes | Yes, with a custody assignment |
| Approve sensitive publication or photo exception | — | Yes, independent of the requester |
| Reject a pending review | — | Yes, independent of the requester |
| Read scoped publication reviews and already approved review previews | Assigned current custody scope | Organization-wide scope |
| Unpublish the current listing | Assigned current custody scope | Organization-wide scope |

A finder cannot make publication decisions about their own submitted item. An active claimant cannot manage publication for the item they seek. Organization memberships and custody assignments are checked inside write transactions. Django superuser privileges alone confer no domain authority. A selected tenant in Django admin does not grant a member access to another tenant's queue.

## Versioned endpoints

All paths below follow `/api/v1/staff/{organization_uuid}/`. Writes use Django session authentication and CSRF. Item and review identifiers are UUIDs. A stale publication revision is a validation error. Missing or out-of-scope resources are handled by the existing API boundary. Role failures use the existing permission response.

| Method | Path | Payload |
| --- | --- | --- |
| GET | `publication-reviews/` | Scoped pending queue |
| GET | `items/{item}/publication/` | Scoped current review |
| GET | `items/{item}/publication/previews/{image}/` | Guarded sanitized review preview |
| POST | `items/{item}/publication/request/` | `description_en` and/or `description_ml`, `reviewed: true`, optional `sensitive` |
| POST | `items/{item}/publication/publish/` | `revision`, `reviewed: true` |
| POST | `items/{item}/publication/approve/` | `revision`, `reviewed: true` |
| POST | `items/{item}/publication/reject/` | `revision`, `reason` |
| POST | `items/{item}/publication/photo-exception/` | `revision`, `reason` |
| POST | `items/{item}/publication/unpublish/` | `revision`, `reason`. Returns 204. |

For withdrawal and rejection choose `privacy`, `incorrect_details` or `custody_review`. For a sensitive photo exception choose `privacy` or `unsafe_photo`. These codes convey the operational reason and avoid storing private narratives in audit.

Example ordinary review request and excerpt of its response:

```json
{"description_en":"Black backpack","description_ml":"കറുത്ത ബാഗ്","reviewed":true}
```

```json
{"revision":"f506ca5b-5246-4455-8c66-a098b02c7853","state":"pending","sensitive":false,"approved_preview_count":1}
```

Post `{"revision":"f506ca5b-5246-4455-8c66-a098b02c7853","reviewed":true}` to the ordinary publication endpoint after checking the reviewed payload. In Django admin, choose a tenant, open **Found items**, and select **Publication reviews**. The review screen shows only the candidate public information and guarded approved preview links. Available actions call the same publication services. Catalog preview URLs include the publication revision and image UUID. An old URL stays unavailable after a new review is published.

## Transactions and database protection

A one-to-one PublicationReview belongs to a FoundItem. It binds the submitted description, reviewed location label, category, sensitivity, approved preview tokens and actor information to a revision. The public read checks live catalog opt-in, tenant, custody site and category state. It reads reviewed fields and exact approved preview tokens from that revision. The media file response rechecks eligibility and disables caching. The request validates the shape of the text and requires staff attestation. Human review remains responsible for identifying names, concealed ownership clues, precise addresses and identifying features visible in the photograph.

Commands lock the organization, membership, item, custody site and assignment in the existing order. They check the category and current approved previews while holding the item lock. Image approval, revocation or deletion of an approved preview invalidates a pending review or withdraws a listed item. Draft photos alone do not affect the public photo set. Claim approval, custody transfer and manual withdrawal serialize through the same item lock. The audit event commits with the corresponding write. PostgreSQL rejects raw listing without a valid review and protects the listed review and approved photo set. Direct database administration still requires the existing restricted-role and audit controls.

Phase 3.11 records that were already listed without a trusted review move to held during upgrade. Their custody and claim records remain. Downgrade also returns listings to held to prevent the previous catalog from exposing unreviewed intake text. The prior audit allowlist prevents a downgrade once newer publication audit rows are present.

## Verification

The service-driven HTTP test receives an item, prepares and approves a synthetic preview, requests review, publishes, accepts competing claims, records evidence and ownership approval, and completes handover. Publication concurrency tests use separate PostgreSQL transactions and verify each competing operation waited on a lock. Existing privacy, hold, retention and claims tests remain in the full suite. [Learning notes](learning/PHASE_3_11_1_EXPLANATION.md)
