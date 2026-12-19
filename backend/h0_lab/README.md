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
The H0 SQLite prototype has no PostgreSQL adapter; see the
H1 PostgreSQL modules below. No real email is sent and no production migration
has been performed; full API parity remains a gate. All of these remain explicit future gates before any cutover.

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

## H1 follow-up — PostgreSQL 17 + SMTP wiring (synthetic only)

- `h1_pg.py`: loopback PostgreSQL OTP/session adapter.
- `h1_api.py`: HUB auth, New Entry, existing decisions and planning APIs.
- `h1_smtp.py`: SMTP TLS adapter tested with fake transport, no live email.
- `h1_migration_verify.py`: read-only JSONL checksum/orphan checks.
- `H1_REPORT.md`: scope/results and remaining NO GO blockers.
- `H1_HOSTINGER_PREFLIGHT.md`: H2 staging gates and rollback.

CI uses an ephemeral GitHub-hosted PostgreSQL 17 service for synthetic tests.
It does NOT deploy or contact Hostinger, Render, Supabase production or Shopify.
H1 cannot start without `H1_LAB_ONLY=1` and cannot connect to non-loopback DBs.


## H3-G.4-A — private HUB staging candidate (DRAFT, synthetic only)

The original H1 loopback-only adapter is **unchanged**. H3 uses a separate
strict adapter in h3_staging.py with exactly one permitted Docker hostname
(eccomi-hub-staging-pg17), database (hub_staging), user (hub_stage_admin),
and port (5432). No hostaddr, alternative libpq connection parameters,
ambient PG* overrides or non-synthetic email recipients are accepted.

H1_LAB_ONLY=1 and H3_STAGING_ONLY=1 are required; these flags do not replace
runtime Docker isolation checks. Never expose a port, mount Docker socket,
connect EDU/APP networks or use live accounts.

The six-table schema design remains migrations/001_postgres_target.sql;
migrations/002_h3_synthetic_seed.sql holds CEO/Manager/Operator synthetic
identities at h3.invalid and one synthetic record in each other HUB table.
That seed refuses wrong DB/role or nonempty HUB tables. The seed has
**not** been executed on Hostinger by this step.

h3_qa_runner.py is a future private, in-process TestClient smoke checker.
No SMTP or public HTTP listener is used; OTP codes exist only in the
injected synthetic sink. The CI test uses only an ephemeral PostgreSQL 17
service; it does not connect to Hostinger.

**Read H3_G4A_REPORT.md before proposing H3-G.4-B**. The first
Hostinger schema application, staging QA runtime, backup validation and
rollback require separately approved commands. No real data import or
production switch until an offsite backup is verified.
