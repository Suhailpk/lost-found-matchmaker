# Authentication architecture and local operation

The existing AbstractUser extension and migration history are retained. Ordinary public registration creates an active user with Django privilege flags false and no memberships, assignments or platform permissions. A table lock serializes the short case-insensitive cross-column identity check and insertion on PostgreSQL; the existing unique keys also protect exact duplicates. Hashing occurs outside the table lock. Legacy or externally provisioned collisions fail closed at login and recovery. Administrative provisioning must check case-insensitive username/email collisions as well; direct writes are not covered by the public registration service. No existing users are changed. Registration does not verify email ownership.

Server authority lives in accounts services and organizations authorization. Session login uses Django authentication, rotates the session key and CSRF token; password changes verify the current password and update the current session hash. Other sessions stop authenticating when password hashes change. Reset locks the user row while checking and consuming the Django token; concurrent reuse cannot both succeed. POST logout invalidates the backing session. Guest CSRF is explicitly checked even when DRF would skip the session authentication check. Same-origin Vite proxy preserves the incoming Host so Django's Origin validation remains meaningful.

React AuthProvider owns the runtime-validated identity in memory. ProtectedRoute allows owner routes only for verified active accounts, and the staff route also requires a verified organization UUID with current operational assignments. The staff chooser always offers explicit organization selection. Account can show non-operational membership context without granting a staff desk. Known internal path templates constrain post-login return; external, malformed, encoded or unauthorized paths are rejected. On route change, browser focus, document visibility and cross-tab session notification, identity is rechecked. AbortController and generation checks prevent stale responses from resurrecting old sessions; confirmed logout clears the client token and identity. Expired, unavailable and denied states fail closed. Future private feature caches must be cleared and pending requests canceled when identity or scope changes.

## Local safeguards

| Operation | Network budget | Identity budget | Window |
| --- | --- | --- | --- |
| Login | 20 | 5 | 300 seconds |
| Register | 10 | 3 | 300 seconds |
| Recovery request | 10 | 3 | 900 seconds |
| Recovery confirmation | 20 | 5 | 900 seconds |

The bounded process-local store uses REMOTE_ADDR (no forwarded-header trust), salted identity keys and expiration. Login aliases share an account budget where uniquely resolved. These prototype limits reduce guessing and request bursts; shared multi-worker throttling, trusted proxy topology and abuse monitoring require production design. The maximum bucket count is 4096. AI throttles remain unchanged.

## Start local services

From the project root, use the established `bash start.sh` or start individually after checking ports. Keep the existing development database and volumes. For local file-based recovery, use an owner-only mailbox outside Git. Never enable SMTP without approval.

```bash
docker compose start db
install -d -m 700 backend/private/auth-mail
set -a
source .env
set +a
umask 077
DJANGO_DEBUG=1 AUTH_LOCAL_MAIL_DIR="$PWD/backend/private/auth-mail" .venv/bin/python backend/manage.py runserver 127.0.0.1:8002 --noreload
```

In another terminal, from project root:

```bash
cd frontend
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

Use the recovery request page with a synthetic local account; privately open its message in the mailbox and use the link in the same browser. The default mail backend is in-memory (automated tests); the privacy-restricted file mailbox is available only in DEBUG and must be absolute, owner-owned, non-symlink and mode 0700. Remove synthetic recovery files after review. Never paste recovery links into public tickets. The reset page itself is /password-reset; an actual one-use link is required. Trusted origin defaults to http://127.0.0.1:5174. No real mail is sent.

For staff, use authorized existing provisioning through Django admin and organization services. An explicitly authorized platform operator creates the organization and first admin. An active organization administrator grants staff membership and the required location assignment through existing commands. A Django admin login or superuser flag alone does not confer tenant authority. Start at /staff and choose an assigned archive. In Phase 5.11, `/account`, `/staff`, and `ProtectedRoute` disclose explicitly when an `org_admin` account lacks an operational location assignment, while tenant/platform administration remains in Django Admin (`/admin/`) and backend REST endpoints without public privileged registration. No public privileged registration endpoint exists.

Production is separately gated by verified email/account activation, verified email change, approved transactional email, HTTPS and Secure cookie deployment settings, shared throttling and reviewed retention. Keep recovery link secrets out of logs and analytics. Global frontend referrer policy is no-referrer and recovery tokens live in a fragment. The current local account prototype cannot establish verified real-world identity.

[API contract](AUTHENTICATION_API_CONTRACT.md) · [Phase 5.4 report](PHASE_5_4_AUTHENTICATION_REPORT.md) · [Phase 5.11 report](PHASE_5_11_ADMINISTRATION_REPORT.md)
