# Phase 3.9 — Handover and finder events

A **claim** says who should receive an item. A **handover** records an attempt to give it to that person. Keeping them separate lets staff cancel a missed appointment and schedule a replacement while the approval stays valid. Staff can also cancel the approval, which moves the item back to held.

## What happens at the counter

Assigned staff schedule the pickup at the current custody site. At release, staff confirm the claimant and their acknowledgement. Staff record the risk observed at release. If the case is elevated, a second authorized staff member must have verified it independently. The service checks that the approved evidence is still current and generates an opaque confirmation reference. The system stores no identity document, signature image, or contact information for this step.

`claims.handover.schedule_handover`, `cancel_handover`, and `complete_handover` are the command entry points. The claimant and assigned-staff query helpers return pickup details within their own scope and omit the confirmation reference.

```python
from claims.handover import assigned_handovers, claimant_handovers, complete_handover
from claims.models import VerificationRisk

pickup = assigned_handovers(staff, organization.pk).get(public_id=pickup_uuid)
complete_handover(
    actor=staff,
    organization_id=organization.pk,
    handover_id=pickup["id"],
    confirmed_recipient_id=confirmed_claimant_id,
    acknowledged=True,
    observed_risk=VerificationRisk.ORDINARY,
)

history = claimant_handovers(claimant)
```

The command expects staff to confirm the recipient and assess risk before invoking it. It defaults to leaving the linked lost report open. Pass `resolve_linked_report=True` to resolve the approved claimant's own linked open report.

## Why the release is atomic

The service locks the item and relevant rows before changing them. A second release waits, rechecks the attempt and returns the original result if the same pickup already completed. PostgreSQL also has a partial unique index that allows only one completed handover per item. Composite foreign keys ensure that the claim, item, location and organization agree, even for bulk database writes.

The transaction saves the handover, fulfils the winner's claim, expires live competitors, returns the item, optionally resolves the linked report and writes audit. An audit failure rolls back all of those writes. The locks protect database state. Staff remain responsible for following the physical release procedure when the database reports failure.

## Why receipt and recovery are different events

`found_report.accepted` records physical receipt from a finder. `handover.completed` records the item's return to the claimant. Future rewards can distinguish those milestones using internal item, report and finder IDs. The recovery event is unique per handover and carries no proof reference or claim evidence.

Risk thresholds, reviewer reassignment, retention procedures and finder reward policy still require follow-up. Pickup endpoints and administration are part of Phase 3.10. [Workflow and constraints](../database/STATUS_WORKFLOWS.md#handovers)
