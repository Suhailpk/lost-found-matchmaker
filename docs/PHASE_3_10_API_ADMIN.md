# Phase 3.10 — API and Django admin

The API uses the existing Django session. A signed-in client can obtain a masked token from `GET /api/v1/csrf/` and send it in `X-CSRFToken` with its session cookie on writes. The phase adds no sign-in, registration or token-authentication workflow. JSON is the default input. Endpoints that take a file also accept multipart form data. Send only documented fields. Lists use `limit` and `offset` with a default of 25 and a maximum page size of 100. API responses and media routes disable caching. [DRF session authentication](https://www.django-rest-framework.org/api-guide/authentication/#sessionauthentication)

All business resource references below use public UUIDs. In tenant management, an authorized organization admin uses a known account username for membership and assignment commands. No global account search endpoint is provided. Missing and out-of-scope resources return the same 404 response. Authentication or CSRF denial returns 403. A properly scoped command can still return 400 if its inputs or current state are invalid.

## Catalog and account routes

All paths in the tables are relative to `/api/v1/`. Safe GET routes also support HEAD.

| Method | Path | Purpose and body |
| --- | --- | --- |
| GET | `catalog/`, `catalog/{item}/` | Public item UUID, bilingual descriptions, category, public custody label and approved preview URLs. Available only for listed items at active locations of active opt-in organizations. |
| GET | `categories/` | Public active category UUIDs and names. |
| GET | `organizations/` | Signed-in user's active organizations. |
| GET | `locations/intake/`, `locations/lost/` | Signed-in intake locations and separately eligible lost-report locations. Intake includes the target organization's UUID. |

## Owner routes

| Method | Path | Purpose and body |
| --- | --- | --- |
| GET, POST | `owner/organizations/{org}/found-reports/` | List or submit the user's found reports. Submit `intake_location`, `category`, at least one of `description_en` and `description_ml`, and optional `found_location`, `found_location_hint`, `found_on`. The discovery place is required by the service. |
| GET, POST | `owner/lost-reports/` | List or create owner-private reports. Submit `category`, bilingual description fields and optional `lost_from` and `lost_until`. |
| GET, PUT | `owner/lost-reports/{report}/` | Read or replace the editable text and loss dates. Omitting a date clears it. Omitting `category` preserves it. |
| POST | `owner/lost-reports/{report}/state/` | Set `action` to `open`, `withdraw` or `resolve`. |
| PUT, DELETE | `owner/lost-reports/{report}/locations/{location}/` | Select with an optional private `location_hint`, or remove a selected location. |
| GET, POST | `owner/lost-reports/{report}/images/` | List images or upload `source` with optional `position`. |
| DELETE | `owner/lost-reports/{report}/images/{image}/` | Request private image deletion. |
| GET, POST | `owner/claims/` | List claims or submit `found_item` with an optional own `lost_report`. |
| GET, POST | `owner/claims/{claim}/` and `owner/claims/{claim}/withdraw/` | Read the claim with GET. POST an empty object to withdraw. |
| GET, POST | `owner/claims/{claim}/evidence/` | List or add a `statement`, file `source`, or both. |
| GET | `owner/claims/{claim}/evidence/{evidence}/attachment/` | Download a private attachment using the evidence UUID. |
| GET | `owner/claims/{claim}/requests/`, `owner/pickups/` | Read evidence request times and pickup status in the owner's scope. |

## Staff routes

Paths in this table follow `/api/v1/staff/{org}/`. Staff need an active membership and an active assignment at the relevant intake or current custody site. Organization administrators need an assignment for this work too.

| Method | Path | Purpose and body |
| --- | --- | --- |
| GET | `assigned-locations/`, `found-reports/` | Assigned sites and found report queue. |
| POST | `found-reports/{report}/decision/` | `action: accept` with `received_at`, public-facing bilingual description fields and optional `category`. Or `action: reject` with an approved `reason`. |
| GET, POST | `items/` | Read assigned items or receive one directly with `custody_location`, `category`, `received_at`, bilingual description fields and optional discovery fields. |
| POST | `items/{item}/transfer/` | Transfer a held item to `destination`. Both sites require an assignment. |
| GET, PUT | `items/{item}/private-details/` | Read or set `serial_number` and `verification_notes` under current custody scope. |
| GET, POST | `items/{item}/images/` | List scoped image links or upload `source` with optional `position`. |
| POST | `images/{image}/{operation}/` | `prepare`, `approve`, `revoke`, or `delete`. To approve, inspect the protected preview and send its `X-Image-Preview-Token` value as `preview_token`. |
| GET | `claims/`, `claims/{claim}/` | Assigned claims. The projection omits the owner's private lost-report association. |
| GET | `claims/{claim}/evidence/`, `claims/{claim}/evidence/{evidence}/attachment/` | Read authorized evidence or download an attachment. Storage keys stay server-side. |
| GET | `claims/{claim}/verification/` | Staff-only verification decisions and notes, scoped to the current custodian. |
| POST | `claims/{claim}/verification/{operation}/` | `start` with `risk_level`, `escalate` with an empty body, or `request-evidence`, `verify-independently`, `approve`, `reject`, or `revoke` with optional `notes`. |
| POST, GET | `claims/{claim}/schedule-pickup/` with POST and `pickups/` with GET | Schedule with optional `scheduled_for`, or read assigned pickup records. |
| POST | `pickups/{pickup}/cancel/` or `pickups/{pickup}/complete/` | Cancel with optional `clear_approval` and `notes`. Complete with `recipient_confirmed: true`, `acknowledged: true`, `observed_risk`, and optional `resolve_linked_report`. Staff attest that the recipient is the approved claimant. The server resolves the internal claimant ID and keeps the confirmation reference private. |

Existing media routes retain their authorization and cache controls. `/item-images/public/{revision}/{image}/` rechecks current item and image visibility before serving the derivative. Original and evidence files are private. A cached link or known UUID grants no access.

## Tenant administration and platform routes

Tenant administration paths follow `/api/v1/organizations/{org}/manage/` and require the active organization administrator role.

| Method | Path | Purpose and body |
| --- | --- | --- |
| PUT | `catalog/` | Set `enabled` with a JSON boolean. |
| GET, POST | `locations/` | List or add with `code`, `name`, optional `public_label`. |
| PUT | `locations/{location}/details/`, `locations/{location}/active/` | Set `name` and `public_label`, or set `is_active`. |
| GET, POST | `memberships/` | List or create with `username` and `role`. |
| POST | `memberships/role/`, `memberships/active/` | Send `username` with `role` or `is_active`. |
| GET, POST, PUT | `assignments/` | List, create with `username` and `location`, or change state with those fields plus `is_active`. |
| GET | `audit/` | Scoped timeline with action, subject type and timestamp. |

Platform users with the existing directly granted organization permission can POST to `platform/organizations/` with `name`, `slug` and `initial_admin`. They can POST to `platform/organizations/{org}/status/` with `status` or to `platform/organizations/{org}/bootstrap-admin/` with `username`. The separate direct audit permission allows GET at `platform/organizations/{org}/audit/`. Domain services enforce the existing lifecycle and recovery conditions.

## Django admin

An active Django staff account can select one of its active organizations from the **Organizations** changelist action. The selection is stored in the session and checked on each use. Locations are visible to organization administrators and assigned staff within their respective scopes. Found reports, found items, claims and handovers show minimal read-only records within assigned operational scope. Only tenant administrators can see the selected tenant's audit summaries. Sensitive models including lost reports, evidence, private details and verification logs have no raw Django admin screens.

The catalog enable and disable actions work on one selected organization and call the audited catalog service. The publication review screen also supports sensitive approval, rejection and withdrawal. Other domain writes use the API. Django superuser status alone confers no organization scope. The earlier Django authentication admin remains separate from domain authorization. [Django model admin](https://docs.djangoproject.com/en/5.2/ref/contrib/admin/)

## Scope limits

Phase 3.11.1 adds the scoped publication workflow and replaces the synthetic listing transition in the intake-to-handover test. [Publication API](PHASE_3_11_1_PUBLICATION_WORKFLOW.md) Phase 4.15 integrates `POST /api/v1/matching/search/` using the same DRF `SessionAuthentication`, `IsAuthenticated`, CSRF (`GET /api/v1/csrf/`), `public_found_items()`/`public_images()` allowlists, and `POST /api/v1/owner/claims/` flow without changing any database migrations or existing Phase 3 endpoints. See [Matching API Contract](ai/MATCHING_API_CONTRACT.md) and [Phase 4.15 Report](ai/PHASE_4_15_DJANGO_REST_API_INTEGRATION.md). The original API phase added no migration, deployment changes, shared cache or background jobs.
