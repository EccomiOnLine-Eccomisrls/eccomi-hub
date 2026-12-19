# ECCOMI HUB — H0 Emergency Recovery LAB (DRAFT)

**Status:** isolated synthetic laboratory, **NOT** a production recovery.
**Safety:** not imported by the live \`backend/app/main.py\`, no production DB,
no deploy, no DNS, no Render/Hostinger changes, no Supabase writes.

## Goal

Exercise an independent HUB authentication/data boundary compatible with these
existing UI routes:

- \`POST /v1/auth/request-code\` -> \`{accepted: true}\`
- \`POST /v1/auth/verify-code\` -> access/refresh tokens, expiry, user and role
- \`POST /v1/auth/refresh\` -> rotated tokens
- \`POST /v1/auth/logout\`, \`GET /v1/auth/me\`
- \`GET /v1/entries\` (CEO only)
- \`GET /v1/ecosystems/posta/summary\` and \`/noleggio/summary\`
  (synthetic placeholders, never connect to the actual verticals).

H0 isolates database access and removes calls to Supabase Cloud **within the lab**.
It does NOT yet include a PostgreSQL-backed service implementation, real SMTP
delivery, evaluation/planning writes, production migration, or full regression
coverage. All of these remain explicit future gates before any cutover.

## Run locally (isolated computer/sandbox only)

\`\`\`bash
python -m pip install -r backend/h0_lab/requirements-lab.txt
H0_LAB_ONLY=1 python -m pytest -q backend/h0_lab/tests
\`\`\`

The test suite uses a temporary SQLite file, synthetic \`.invalid\` addresses,
and an injected in-memory OTP sink. It does not open any network connection to
Supabase, Shopify, Posta, Noleggio, Hostinger or Render.

**Never run the lab with real credentials, real customer emails, or a public
network binding.** \`create_app\` refuses to start without \`H0_LAB_ONLY=1\`.
An unavailable mail sink fails closed; OTPs are not returned in HTTP responses.

## Auth and permissions invariants

- Only pre-provisioned active synthetic profiles can obtain codes.
- Unknown profile requests return the same accepted response without a code.
- Codes are cryptographically generated, HMAC-digested, one-time, expire after
  10 min; 5 bad guesses invalidate a code; resend cooldown is 60 s.
- Opaque access and refresh tokens are HMAC-digested at rest.
- Refresh rotates tokens; logout revokes; role checks use server-side profiles.
- Expiration and profile deactivation fail closed.
- The lab uses a dedicated test database, not \`auth.users\` or a Supabase key.

## Database handoff

The **six** source HUB tables are mapped under a private PostgreSQL schema in
\`migrations/001_postgres_target.sql\`; the original \`auth.users\` foreign
keys are replaced by locally stored HUB identities with preserved UUIDs.
The DDL is **a reviewed design artifact, not run**. Use
\`migrations/000_source_readonly_audit.sql\` only for source inventory.

Read \`MIGRATION_PLAN.md\` before proposing a later deployment.

## STOP/NO-GO until separate approval

No production credentials, no source exports, no real OTP sends, no DB writes,
no deployment, no staging exposed to Internet, no DNS, no merge. A production
candidate needs a PostgreSQL driver/adapter, SMTP provider and deliverability
checks, encrypted secrets, HTTPS, audit logs, RLS/ACL review, rate limits
across replicas, export/restore, rollback, and complete client/API regression.
