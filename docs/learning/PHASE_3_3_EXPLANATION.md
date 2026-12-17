# Phase 3.3 explained

## What is audit logging?

An audit event records who changed something, which organization and record were involved, what happened, and when. An application log helps an engineer diagnose a request, error or slow database query. Audit history answers business questions such as who revoked a staff membership. Keeping audit events append-only preserves earlier actions when the current record changes.

Django's `JSONField` stores structured data. PostgreSQL stores this field as JSONB. In this app a role change can store `{"previous_role": "staff", "role": "org_admin"}`. The registry and database checks allow only approved keys and values. A callable `dict` gives each new instance its own empty object.

## Why use a service and a transaction?

The service checks who can act, checks the current state, changes the record, and writes the audit event. Django signals can notify loosely coupled components of a model event, but they often lack the acting user and business intent. Bulk operations also bypass many model signals. Use explicit service code for mandatory audit events.

`transaction.atomic()` groups the changes. When a command raises, PostgreSQL rolls them back. For example, if a membership insert succeeds but the audit insert fails, PostgreSQL removes the uncommitted membership insert too. When both succeed, they commit together.

`select_for_update()` is useful when a decision depends on a row someone else could change. Here the service locks memberships before changing a role or assignment and rechecks the acting admin after waiting. That prevents a command from proceeding on permissions that have just been revoked. PostgreSQL's shared organization lock lets independent child operations run concurrently while lifecycle changes wait.

## Example ORM queries

Use the authorization helper first. It scopes the query to one explicitly selected organization and checks current administrator access when the query runs.

```python
from audit.events import Action, SubjectType
from audit.services import organization_audit_events

recent = organization_audit_events(request.user, selected_organization_id)[:20]
membership_changes = organization_audit_events(
    request.user, selected_organization_id,
).filter(
    action=Action.MEMBERSHIP_ROLE_CHANGED,
    subject_type=SubjectType.MEMBERSHIP,
    subject_id=membership_id,
    metadata__role="org_admin",
)
```

## Example successful and failed transactions

```python
from django.core.exceptions import ValidationError

from organizations.models import OrganizationMembership
from organizations.services import create_membership

# An authorized organization admin creates a membership and one audit event.
membership = create_membership(
    actor=request.user,
    organization_id=selected_organization_id,
    user_id=new_staff_user_id,
    role=OrganizationMembership.Role.STAFF,
)

# Repeating that create with a different role fails without changing history.
try:
    create_membership(
        actor=request.user,
        organization_id=selected_organization_id,
        user_id=new_staff_user_id,
        role=OrganizationMembership.Role.ADMIN,
    )
except ValidationError:
    membership.refresh_from_db()
    assert membership.role == OrganizationMembership.Role.STAFF
```

Use the role change command for a deliberate promotion. If the audit insert fails during such a change, the role update rolls back. An audit subject must belong to the same organization at insertion, even when an event is written through SQL. Read access also checks the caller's active tenant membership and role.

## Technical interview questions

| Question | Answer |
| --- | --- |
| What makes an audit event different from a debug log? | It records a business action with an actor, target, tenant and time. Debug logs diagnose software behavior. |
| Why append a new row for repeated changes? | Earlier rows preserve who did what and in which order. |
| Why use JSONField? | Different actions need different approved fields. JSONB stores that structured data without a nullable column for every action. |
| Why use a callable default? | Each new model instance gets its own dictionary. |
| How do you stop someone adding a private email to metadata? | Exact keys and finite approved values are enforced by the registry and by a PostgreSQL check constraint. |
| When does a transaction roll back? | An unhandled exception leaving the atomic block rolls back the writes made in that block or to its savepoint when nested. |
| When should you acquire a row lock? | Acquire it before a decision that depends on data another transaction could change. |
| Why recheck authorization after locking? | A competing transaction may have revoked the permission while this transaction waited. |
| Why use both model guards and a trigger? | Model guards fail early in Django. The trigger still rejects direct SQL updates and deletes. |
| How can an event refer to a subsequently deleted subject? | The ID is a historical reference checked at insertion. It remains in the audit row without requiring the subject to remain forever. |
| Why avoid signals for mandatory business history? | A signal may lack actor and intent, and some writing paths bypass it. The command already knows the actor and controls transaction order. |
| Can a database owner bypass a trigger? | Yes. An owner can change the schema or disable the trigger. A restricted runtime role and separately authorized maintenance reduce that risk. |
| How does a system event differ from a human event? | The specific system suspension action source allows an absent actor. Human actions carry the existing User ID. |
| Can an organization admin see another tenant's events? | Reading is scoped to an active admin membership in the selected tenant. Exceptional platform review requires a separate grant and an explicit tenant. |
