# Phase 5.4 — Authentication and account management

**Verdict — READY WITH DOCUMENTED LIMITATIONS.** Local prototype account workflows are functional. AUTH-001 / FE-G01 is closed for the local prototype. Production identity and email delivery remain gated. The next phase requires owner visual and functional review.

## Baseline and scope

Branch `feature/frontend-development`, Phase 5.3 baseline `4e51604`. Phase 5.3 had 30 frontend and 374 combined backend/dataset/AI tests. React Router, existing design tokens and approved archival illustration were reused. Landing markup changes are limited to truthful authentication navigation. Found report, claim, staff inventory, custody, handover and AI search pages remain planned placeholders. No model, migration, matching policy, dataset, model artifact, media policy or dependencies changed.

Implemented nine versioned endpoints, owner registration, username/email sign-in, CSRF, session lifecycle, identity and active organization capabilities, profile name update, password change and local recovery. Implemented five account screens (sign-in, registration, recovery request, reset, account settings) and explicit staff chooser. Registration and recovery designs extend the approved Rediscover × The Archive system and await owner visual review. 26 responsive route templates. See [API contract](AUTHENTICATION_API_CONTRACT.md), [architecture](AUTHENTICATION_ARCHITECTURE.md) and [route map](ROUTE_MAP.md).

Two authentication integration defects addressed during verification: Vite's shorthand proxy rewrote Host, causing real browser CSRF Origin rejection; explicit preserve-Host proxy settings fixed it, while Django origin validation remained enabled. An authenticated account header overflowed at tablet width, so mobile navigation extends to 1023px and display labels truncate in the header. A logout routing race was corrected so guest state does not redirect intentional logout back to sign-in.

## Verification

Tests used fresh disposable PostgreSQL 16.14 databases, isolated media and synthetic user accounts. Existing development PostgreSQL 16.16 database was checked read-only for ambiguous identities (0 accounts, 0 collision groups); migration check passed. No development data changed.

| Check | Result |
| --- | --- |
| Baseline frontend typecheck, test, build | Passed; 30/30 tests |
| Django system checks and migration consistency | Passed; no migrations required |
| Fresh Django migrate in isolated test/browser databases | Passed |
| Full Django `manage.py test --noinput` | 329 passed, 0 failed/skipped (19 new auth) |
| Dataset `unittest` | 15 passed |
| AI ML integration `unittest discover -s experiments -p 'test_*ml.py'` | 41 passed |
| Pretrained model `unittest experiments/test_pretrained_model.py` | 8 passed |
| Total backend, dataset and AI regression | 393 passed, 0 failed/skipped |
| `pip check` in both environments | Passed |
| `npm run typecheck` and `npm run build` | Passed |
| `npm test` | 43 passed, 0 failed/skipped, 7 files |
| `npm audit --json` | 0 vulnerabilities |
| Local Django and Vite-proxied /api/health/ | Passed (database ready, anonymous) |

The new Django tests enforce actual guest and logged-in CSRF, concurrent case-variant registration, validation, role escalation denial, ambiguous/inactive account behavior, session and CSRF rotation, membership/assignment revocation, foreign scope denial, read-only email, change/reset token/session invalidation, concurrent reset, throttles and response boundaries. Frontend tests preserve original coverage and exercise runtime parsing, internal redirects, workflows, session recovery/expiry, offline errors, permission revocation and stale responses. Initial frontend runs exposed the logout race and one timeout under concurrent workloads; final stable run passed all 43. jsdom emits canvas warnings for axe color checks; real Chromium axe checks were also executed.

## Browser and accessibility

Using real Chromium, Vite and Django connected to disposable PostgreSQL, we completed guest → registration → email sign-in → owner route → refresh → profile edit → password change → logout → new-password login. Completed recovery from actual file-backend mail, fragment removal, reset and fresh login. A synthetic admin-provisioned staff member selected a verified tenant desk, and foreign tenant route and API access were denied. Browser checked HttpOnly session cookie and keyboard Tab from identifier to password. 35 viewport checks across the five account screens at 320, 375, 390, 768, 1024, 1440 and 1600px had no horizontal overflow. Ten desktop/mobile axe-core runs (390 and 1440) found zero violations. These are targeted checks, not a comprehensive WCAG 2.2 conformance audit.

Private screenshots (ignored Git) under `frontend/.local-review/phase_5_4/` include `sign_in_390.png`, `sign_in_1440.png`, `registration_390.png`, `registration_1440.png`, `account_390.png`, `account_1440.png`, `forgot_password_390.png`, `forgot_password_1440.png`, `password_reset_390.png`, `password_reset_1440.png`, `staff_workspace_1440.png` and `landing_1440.png`. Browser screenshots use disposable synthetic identities only; URL recovery fragments are removed before capture.

Local preview base http://127.0.0.1:5174; visit /, /sign-in, /register, /forgot-password, /password-reset, /account, /owner and /staff. The chooser links /staff/<authorized organization UUID>; a real provisioned account with assignment is required. No synthetic identities were added to the persistent development database.

## Remaining limitations

- Recovery is local-only. Email verification, real identity activation, verified email change, real transactional email, production HTTPS/Secure cookies and distributed abuse controls require separate approval. Direct administrative identity changes can create case-insensitive collisions; such identities fail closed. No silent remediation.
- The local process-relative throttles are bounded and expire; proxy IP is the actual connection address. Future deployment needs explicitly configured trusted proxy handling, shared limits and monitoring.
- Staff desk eligibility comes from current membership and assigned active locations; no privileged auto-selection. Future business feature caches must clear on permission loss.
- Phase 4 remains a controlled local pilot, independent evaluation and production blocked. No thresholds, matching modes, embedding eligibility or ranking changed. Human verification remains mandatory.
- Stitch bulk assets remain private pending clearance, and later frontend workflows and exhaustive accessibility audit remain scheduled.

[Learning guide](PHASE_5_4_EXPLANATION.md) · [Operational instructions](AUTHENTICATION_ARCHITECTURE.md)
