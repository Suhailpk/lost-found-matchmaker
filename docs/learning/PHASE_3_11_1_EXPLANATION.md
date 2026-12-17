# Phase 3.11.1 — Found item publication

A staffed desk can physically hold a backpack before its listing is ready. The inventory record contains the information needed to identify and return it. The public record contains a safe description such as “Black backpack” and an approved preview. Keeping the two separate helps the genuine owner prove their claim using details others cannot see.

## Follow one publication

1. A staff member records receipt. The item becomes held.
2. Staff upload the original, prepare its sanitized derivative and approve what they can actually see in that preview.
3. Assigned staff submit the public text and attest to reviewing the content. The review records the exact version of the description and which approved previews exist.
4. An assigned custodian publishes an ordinary item. A sensitive item needs an independent administrator. A passport may warrant an approved privacy exception with zero public photos.
5. Two owners can submit claims about the same visible item. The catalog continues showing it until ownership approval reserves it. After handover, the inventory status becomes returned.

Use `inventory/publication.py` to follow the commands from request to listing. `PublicationReview` stores one current revision per item. The audit log preserves lifecycle events when a later revision replaces it. `inventory/authorization.py` and `inventory/image_access.py` apply the public read checks. `inventory/migrations/0011_guard_publication.py` contains the database protections.

## When something changes

If a preview contains a reflection with a serial number, assigned staff can revoke it. The same transaction withdraws the old listing. An approved replacement needs a fresh review and receives a new publication revision. Even a bookmarked preview from the old revision remains inaccessible. A pending claimant's evidence stays in its restricted scope.

If staff transfer custody while another person is about to publish, both commands need the item row lock. The second reads the state committed by the first. A review at the old site cannot publish at the new site. If audit recording fails, the transaction rolls back the publication changes together.

## Interview questions

| Question | Answer |
| --- | --- |
| Why have a publication review alongside FoundItem? | It binds the specific public text, photos, site and decision separately from private intake and custody. |
| Why use the existing held and listed states? | A pending decision belongs to the review. The item stays held until the review and listing commit together. |
| Why check a review revision? | It prevents approval or withdrawal of content different from what the caller inspected. |
| Why check authorization inside the transaction? | Permission can change after the initial request. Locks let the operation recheck current membership and assignment before it writes. |
| Why preserve claims when staff unpublish? | A visibility change does not cancel anyone's claim or remove evidence. It pauses new claims and prevents reservation until republication. |
| Why add a PostgreSQL trigger? | Bulk updates and direct SQL skip Django validation. The trigger rejects listing without a valid reviewed record. |
| Why have a separate publication sensitivity flag? | Public exposure risk and the strength of evidence for transfer are different decisions. |
| What is included in an audit event? | The tenant, actor, subject and a small typed payload such as a reason code. Private text and file paths stay outside audit. |
| Do sanitized previews prevent all disclosure? | Sanitizing removes hidden metadata. Staff still inspect visible content, including clues or identifiers. |
| How do you test concurrent updates? | Run independent transactions against disposable PostgreSQL and observe the lock wait before releasing the first transaction. Verify both the final state and the audit rows. |

[Publication API and permission matrix](../PHASE_3_11_1_PUBLICATION_WORKFLOW.md)
