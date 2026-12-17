# Status workflows

State-changing commands authorize the actor and validate the current state inside the transaction described in the [constraints](DATABASE_CONSTRAINTS.md). Numeric IDs and status flags alone never confer permission. An omitted transition is invalid. The runtime records actor, time, subject and any allowed reason code on significant transitions. Terminal business states remain available to authorized historical and retention processes.

## Organizations

| From | To | Actor and conditions |
| --- | --- | --- |
| New | pending | Explicitly granted platform operator registers the organization and designates its initial active admin account in the same audited transaction. |
| pending | active | Explicitly granted platform operator verifies onboarding and activates the organization once it has an active admin. |
| active | suspended | Explicitly granted platform operator or the trusted policy suspension command pauses new intake, claims and routine custody mutations. Hide public listings and pause jobs. Emergency release or transfer, if required, needs an explicitly audited platform exception with the same custody and claim safeguards. |
| suspended | active | Platform operator reactivates and reviews access and listings. |
| pending, active, suspended | archived | Platform operator confirms no live reports, unresolved custody, claims or planned handovers. For a suspended tenant needing normal closure actions, reactivate under controlled access before archiving. Terminal. |

Location, membership and assignment activity follow the tenant's state. Handle pending intake and physical custody before deactivating a location. Exclude it from matches on owners' lost reports without granting the organization access to those reports. Archiving or suspending preserves history and blocks tenant-admin reads. A separately authorized platform reviewer can select that tenant and read its history. [Audit architecture](AUDIT_LOGGING.md)

## Found reports

| From | To | Actor and conditions |
| --- | --- | --- |
| New | pending | Authenticated finder submits one report to an active intake location. The submission remains private. |
| pending | accepted | Assigned reviewer distinct from the finder records approval and physical receipt at the intake location. Create the held item and audited contribution in the same transaction. Early screening may happen while pending. Terminal. |
| pending | rejected | Assigned reviewer records a reason such as duplicate, ineligible or drop-off failure. Terminal. |

An accepted report has exactly one item through the intake service and its unique source link. Repeated acceptance returns that item when permitted. Original report text and finder attribution remain available only to authorized views. Acceptance records the matching receipt and uses a staff-supplied item description. Staff direct intake starts in the FoundItem workflow.

## Found items

| From | To | Actor and conditions |
| --- | --- | --- |
| New | held | Assigned staff records verified physical receipt or accepts a found report. Keep the item private pending listing review. |
| held | listed | Assigned staff can publish an ordinary item with a reviewed description and an approved preview. Sensitive publication needs an independent tenant administrator and an approved preview or a recorded photo exception. Organization opt-in and active custody are required. |
| listed | held | Assigned staff or a tenant administrator unpublishes with a structured reason. Changes to an approved preview also withdraw the listing. Pending claims and custody remain intact. |
| listed | held | Assigned custodian pauses visibility and claim approval, for example for a correction or custody transfer. Pending claims may remain. |
| listed | reserved | Assigned staff approves exactly one verified claim. The approval and reservation commit together. |
| reserved | held | Assigned staff cancels approval and any scheduled handover. A staff review is required to list it again. |
| reserved | returned | Assigned staff completes the winning claim's handover and expires the other live claims. Terminal. |
| held, listed | retired | Assigned staff records a permitted physical disposition and closes competing claims. Terminal. |

Phase 3.4 custody transfers operate on held items and write a history event including both locations. The actor must be assigned to both sites. Transfers and material public edits on a listed item require validating the public projection again. Keep discovery facts independent of custody changes.

## Lost reports

| From | To | Actor and conditions |
| --- | --- | --- |
| New | draft | Owner creates a single private report with optional locations across multiple participating organizations. |
| draft | open | Owner supplies a category, a description in at least one language and one or more active locations in participating organizations. |
| draft, open | withdrawn | Owner closes the report. Terminal. |
| open | resolved | Owner marks it found independently, or a completed handover resolves the associated open report. Terminal. |
| open | expired | Scoped scheduled job applies a confirmed inactivity policy. Terminal. |

Editing an open report preserves at least one eligible location. Later organization opt-out or suspension, or location deactivation, leaves the stored selection intact while excluding its candidates from future matching. The owner can add an eligible location or close the report. Expiration scheduling is a later workflow. Closing a report ends candidate generation. An associated ownership claim follows its own lifecycle, and a loss report's closure alone does not decide the claim.

## Claims

| From | To | Actor and conditions |
| --- | --- | --- |
| New | submitted | Active claimant can access the listed item at an active custody location within an active, catalog-enabled organization. The server derives tenant and enforces active uniqueness. |
| submitted | under_review | Assigned custodian starts ownership verification with a recorded primary reviewer and ordinary or elevated risk. |
| submitted, under_review | withdrawn | Claimant withdraws before approval. Terminal. |
| submitted, under_review | expired | Scoped staff or job closes an abandoned application under policy, or item return or retirement closes all competing applications. Terminal. |
| under_review | rejected | Assigned reviewer records a failed verification. Terminal. |
| under_review | approved | Assigned reviewer records a verified outcome and approval in one transaction. Require listed custody and no other approved claim. Approver differs from claimant. Elevated-risk claims also require independent verification. |
| approved | cancelled | Assigned staff records revocation, including cancellation requested by the claimant. Move the item to held and preserve approval history. Close any scheduled attempt in the same transaction. Terminal. |
| approved | fulfilled | Authorized handover completes. Keep the historic approval actor and time. Terminal. |

Phase 3.7 implements submission, owner withdrawal and adding evidence while submitted or under review. Phase 3.8 implements staff review, verification decisions and reservation, including approval revocation. Staff read through current custody scope, with the owner's private linked report excluded. While an item is reserved, other existing claims may remain submitted or under review. New claims require the listed state. A rejection can be followed by a new application where abuse policy permits it. The approving verifier and handover staff may be the same person for ordinary cases. In high-value, suspicious or disputed cases an independent authorized staff member also verifies ownership. Nobody reviews their own claim or finder contribution.

## Ownership verification

| Derived stage | Action and result |
| --- | --- |
| Unreviewed | A submitted claim enters review. The reviewer reads only evidence for the authorized item. |
| In review | The primary reviewer can request evidence or escalate ordinary risk. Evidence requests may recur. Claimants see request markers and can append evidence while submitted or under review. Review notes remain staff-only. |
| Independently verified | For an elevated-risk case, a second assigned reviewer distinct from the primary reviewer and claimant records `independent_verified` before approval. Keep the claim under review until primary approval. Recheck independent staff authority at approval and obtain a fresh independent decision if evidence was added or requested afterward. |
| Verified | Append `verified` with staff attribution and approve the claim atomically. Verification has no independent mutable status column. |
| Failed | Append `failed` and reject the claim atomically. |
| Revoked | Append `revoked` to a previously verified claim during approved-claim cancellation. Earlier decisions remain in the log. |

Confirm item-specific evidence in service code. A match score can help find a candidate. Staff verification governs ownership approval.

## Handovers

| From | To | Actor and conditions |
| --- | --- | --- |
| New | scheduled | Assigned custodian confirms a reserved item, approved claim, and current custody location. Scheduling can happen immediately for an in-person pickup. |
| scheduled | cancelled | Assigned staff cancels an attempt. The claim can stay approved for rescheduling, or approval can be cancelled in the same transaction. Terminal attempt. |
| scheduled | completed | Assigned staff checks recipient identity and current risk requirements, attests to the approved claimant's acknowledgement and generates an opaque confirmation reference, and completes the item and claim together. Terminal attempt. |

Completion also expires submitted and under-review competitors, optionally resolves the claimant's linked open LostReport, and records the recovery event. A changed custody site requires cancellation and rescheduling at the current site. If observed risk rises after approval, staff record the escalation and a distinct, currently authorized reviewer verifies ownership before release. Evidence added after the primary approval requires revocation and a new review. An authorized completion retry returns the original result. Staff mediate any dispute using retained history. Courier delivery is a later design.

## Audit events used for rewards

Append `found_report.accepted` against the FoundReport in the acceptance transaction with internal item and credited finder IDs. Append `handover.completed` against the Handover when recovery succeeds, with item and, for a credited finder, the source report and finder IDs. Audit metadata contains internal references and reason codes only. A future program grants partial digital points once at verified custody and additional points once at confirmed recovery. Optional money requires confirmed return. Staff can receive digital recognition, while staff monetary awards need tenant policy approval and an independent reviewer. Check the credited identity and deduplicate by report and award stage. Nobody approves their own award.
