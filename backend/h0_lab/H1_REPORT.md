# ECCOMI HUB — STEP H1 — EMERGENCY RECOVERY IMPLEMENTATION

Date: 19 December 2026.
Branch: lab/h0-emergency-recovery-20261219
PR: https://github.com/EccomiOnLine-Eccomisrls/eccomi-hub/pull/24
Status: DRAFT, NO MERGE, NO DEPLOY, NO HOSTINGER/DNS/PROD WRITES.

## Deliverables built

1. h1_pg.py: PostgreSQL 17 backing store using psycopg3 on explicit
   loopback only; OTP issuance/verification, expiry, 5-attempt lockout,
   resend cooldown, HMAC digests, refresh rotation, revocation and
   active-profile authorization. Source Supabase REST/Auth is not used.
2. h1_smtp.py: injected SMTP adapter requiring TLS (STARTTLS on 587,
   implicit TLS on 465), authenticated sender. H1 rejects real recipients;
   tests use fake sockets; NO real email has been sent.
3. h1_api.py: protected FastAPI service, compatible auth/session
   payloads, local HUB New Entry persistence and transitions, existing
   evaluation decision flow, planning save/advance, /v1/team/me.
   Posta/Noleggio have safe synthetic responses. Production AI scoring,
   real Posta/Noleggio and full team administration are NOT connected.
4. h1_migration_verify.py: six-table JSONL manifest builder with SHA-256,
   row counts, duplicate-ID checks and reference/orphan detection.
   It inspects only local files from a future authorized export;
   NO real export is produced or stored in GitHub.
5. migrations/001_postgres_target.sql: standalone private schema for
   exactly six HUB tables plus opaque session/OTP tables. Original HUB UUIDs
   preserved; auth.users FKs remapped only to HUB-specific identities.
6. GitHub Actions runner with an EPHEMERAL PostgreSQL 17 container and
   synthetic account test suites; two existing React/build checks remain.
7. H1_HOSTINGER_PREFLIGHT.md: isolation, secrets, network, capacity,
   SMTP, backup/restore and rollback gates for next approval.

## Verified source inventory (read-only)

ECCOMI HUB Cloud source (separate EDU app tables out of scope):
- hub_profiles: 2 rows
- hub_entries: 1
- hub_evaluations: 1
- hub_events: 243
- hub_manager_delegations: 1
- hub_project_plans: 1

Five checked profile relationship classes showed 0 orphans. This does
not constitute a consistent export nor verify every data invariant.

## Explicit NO GO for production

The current Render HUB uses Supabase Cloud and still has the known 402
storage-quota dependency. H1 isolated code is NOT imported into the
production backend. Do not equate synthetic tests with real SMTP success,
a production backup, or verified restore of the 249 records.

Before any cutover: complete evaluation scoring parity, external connector
verification, all manager/team routes, transactional sync, authorization
threat modeling, production-grade rate limiting and per-IP abuse protection,
SMTP delivery and auth identity binding. Next proposed H2 is a
separately approved Hostinger isolated preflight/test only, with no switch.

## Validation

Test results are GitHub Actions CI artifacts linked from PR #24. Every run
must be judged by its latest commit SHA, not older successful runs.
