# Authentication API contract — Phase 5.4

All paths below use the prefix `/api/v1/auth/`; trailing slashes are required. Use JSON, same-origin cookies, and `X-CSRFToken` on every unsafe method, including guest operations. First GET `csrf/` to receive a masked token and cookie. All responses use no-store caching. The existing authenticated `/api/v1/csrf/` is unchanged.

| Path | Method | Access | Request fields | Success |
| --- | --- | --- | --- | --- |
| csrf/ | GET | Anyone | — | 200 `csrf_token` |
| register/ | POST | Anyone | username, email, first_name, last_name, password, confirm_password | 201 message; sign in separately |
| login/ | POST | Anyone | identifier, password | 200 identity below, plus rotated csrf_token |
| logout/ | POST | Active session | {} | 204; invalidated session |
| me/ | GET | Active session | — | 200 identity |
| profile/ | PATCH | Active session | first_name and/or last_name | 200 updated identity |
| password/change/ | POST | Active session | current_password, password, confirm_password | 200 message and csrf_token |
| password/reset/ | POST | Anyone | email | 200 generic message |
| password/reset/confirm/ | POST | Anyone | uid, token, password, confirm_password | 200 message; fresh login required |

None use pagination. Unknown payload keys, malformed fields, invalid credentials and validation failures return 400. Incorrect login returns the same `invalid_credentials` code and generic detail for unknown, ambiguous, inactive or wrong-password accounts. Missing/invalid session or CSRF returns 403; unsupported method 405; unsupported content type 415; oversized declared request 413. Rate limits return 429 with `rate_limited` and integer Retry-After seconds. Treat unexpected 5xx/network failure as unavailable, never as authority to display private content. Field errors are DRF string/list values. Password input is capped at 1024 characters without trimming or silent truncation.

Illustrative identity (synthetic):

```json
{
  "user": {
    "username": "example_owner",
    "email": "owner@example.test",
    "first_name": "Example",
    "last_name": "Owner",
    "display_name": "Example Owner"
  },
  "capabilities": {
    "can_use_owner_workspace": true,
    "organizations": [
      {
        "public_id": "11111111-1111-4111-8111-111111111111",
        "name": "Example archive",
        "role": "staff",
        "can_use_staff_workspace": true,
        "can_manage_organization": false
      }
    ]
  }
}
```

Only active memberships of active organizations are returned. Both staff and org_admin need an active assigned location for the operational workspace; org_admin can separately manage its organization under existing permissions. The browser never receives internal user IDs, global Django privilege flags or unrelated organization data. Underlying APIs continue their own authorization checks.

Register sends both name keys (empty strings allowed), a valid username and email, and matching passwords. Profile editing accepts names only. Email remains read-only pending secure change verification. Login accepts case-insensitive username or email (both columns checked; collisions denied). Existing exact database uniqueness remains unchanged.

Recovery request returns the same message for eligible or absent accounts. Development mail links point to configured localhost frontend origin with uid and token in the URL fragment, consumed into memory and removed by the page. Tokens expire after 3600 seconds, and password change makes prior tokens invalid. No actual recovery tokens belong in logs, screenshots or source control.

[Implementation](../../backend/accounts/api.py) · [Frontend client](../../frontend/src/auth/authApi.ts) · [Architecture and local operation](AUTHENTICATION_ARCHITECTURE.md)
