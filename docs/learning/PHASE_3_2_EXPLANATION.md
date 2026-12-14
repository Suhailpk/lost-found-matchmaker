# Phase 3.2 explained

## Why four tables?

| Table | What a row means |
| --- | --- |
| Organization | An independent operator, such as a railway authority or a shopping mall. It owns locations and staff permissions. |
| Location | One site managed by that organization. A site can close while its historical identity remains. |
| OrganizationMembership | A user has a role in one specific organization. The same account can be an admin at the railway and ordinary staff at the mall. |
| StaffLocationAssignment | One membership can work at one location. Two assignment rows let the same person operate at two sites. |

A foreign key points to a real row. For example, `Location.organization_id` points to the organization that operates the location. A membership points to `User` and `Organization`. An assignment points to its membership, location and organization. Keeping the links in their own tables gives each membership and assignment an independent active flag.

## How PostgreSQL keeps organizations separate

A normal foreign key can confirm that the membership exists and that the location exists. PostgreSQL also needs to check that they belong to the same organization. The assignment stores one organization ID and PostgreSQL checks it twice.

| Assignment key | Must exist on |
| --- | --- |
| `(membership_id, organization_id)` | OrganizationMembership `(id, organization_id)` |
| `(location_id, organization_id)` | Location `(id, organization_id)` |

A **composite foreign key** looks up both values together. A railway membership paired with a mall location fails because at least one pair is missing. PostgreSQL requires the exact referenced key pairs to be unique. The Django models keep the normal foreign keys for joins, and the reversible SQL migration adds the two database checks. [PostgreSQL foreign keys](https://www.postgresql.org/docs/16/ddl-constraints.html#DDL-CONSTRAINTS-FK), [Django RunSQL](https://docs.djangoproject.com/en/5.2/ref/migration-operations/#runsql)

A **unique constraint** also keeps each location code unique within its organization, each user membership unique within its organization, and each location assignment unique within its membership. Two organizations can each have a site called `main`. Revoke a membership or assignment by deactivating it. A later reinstatement can reuse the same row.

Django's `clean()` provides useful feedback when validation is explicitly run. Ordinary `save()`, `bulk_create()`, queryset updates and direct SQL can write without running it. A database constraint still applies to those writes and guards concurrent writes. The database verifies the stored relationships. The service uses the current statuses and role to decide what a particular user can do.

## Query examples

Resolve the selected organization from its public ID. Pass its internal ID to the authorization helpers, which expect the current authenticated user or Django's anonymous user object.

```python
from organizations.authorization import (
    authorized_locations,
    has_active_assignment,
    has_active_membership,
    is_organization_admin,
)
from organizations.models import Organization

organization = Organization.objects.get(public_id=selected_organization_uuid)

can_enter = has_active_membership(request.user, organization.pk)
can_manage_members = is_organization_admin(request.user, organization.pk)
site_codes = authorized_locations(request.user, organization.pk).values_list(
    "code", flat=True,
)
can_operate_at_site = has_active_assignment(request.user, organization.pk, location_pk)
```

`authorized_locations()` returns a queryset. It can be narrowed by location name or code before it runs. Every check uses an active organization, active account and active membership. Location checks also require an active location and an active assignment. An organization administrator needs a location assignment for operational work. Use the same checks inside the transaction when a later phase adds a command that changes operational data.

## Interview questions

| Question | Answer |
| --- | --- |
| Why have a membership table? | A role belongs to the pair of user and organization. The table stores that role and lets one organization revoke access independently. |
| Why keep an assignment table too? | A membership can cover multiple sites. Each site can be granted or revoked independently. |
| Why put the organization ID on the assignment? | The same stored value participates in both composite foreign keys, so PostgreSQL can verify both parents belong to it. |
| Why keep an internal integer ID and a public UUID? | Integer IDs support compact joins. Public UUIDs give callers stable external identifiers. Access still requires authorization. |
| Can Django's `is_staff` make someone an organization administrator? | Django uses that flag for its admin site. The organization service checks the role on an active membership in the selected tenant. |
| Why have both a database constraint and an authorization check? | The database rejects inconsistent data from any writer. Authorization checks whether the current user can act in this context right now. |
| What happens to data when the composite-FK migration is reversed? | Reversing `0002` drops its two checks and keeps the tables and rows. Reversing the initial migration also removes the organization tables. Rollback tests use disposable PostgreSQL databases. |
