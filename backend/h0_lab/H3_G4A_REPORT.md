# ECCOMI HUB — H3-G.4-A — PRIVATE STAGING ADAPTER & SYNTHETIC QA

Date: 19 December 2026  
Branch: lab/h0-emergency-recovery-20261219  
PR: https://github.com/EccomiOnLine-Eccomisrls/eccomi-hub/pull/24  
Status: **DRAFT — NO DEPLOY — NO MERGE — NO HOSTINGER WRITE**

## Scope and changes

- **backend/h0_lab/h3_staging.py**: separate H3-only adapter; original
  H1 LoopbackPostgres and live Render backend remain untouched.
  Single permitted host: eccomi-hub-staging-pg17 (Docker DNS);
  port 5432, database hub_staging, role hub_stage_admin, password required.
  Both H1_LAB_ONLY=1 and H3_STAGING_ONLY=1 required at construction AND
  connection time. Extra libpq parameters and ambient PGHOSTADDR,
  PGHOST, PGSERVICE, PGPASSWORD, etc. rejected.
  Verifies current database and role before allowing writes.
  This adapter is **not proof** of Docker network isolation:
  H3-G.4-B must inspect runtime container network explicitly.
- **H3SyntheticOtpSink**: fully in-process, accepts only addresses at
  @h3.invalid. No SMTP provider, API responses, logs, or external mail.
  The six-digit code is accessible to the injected synthetic QA process
  only; actual people cannot sign in.
- **migrations/002_h3_synthetic_seed.sql**: stable synthetic CEO/Manager/
  Operator, sample Entry, Evaluation, Event, Delegation and Plan.
  Refuses incorrect database or role, missing schema, and nonempty
  HUB tables. DOES NOT delete or update existing rows.
- **backend/h0_lab/h3_qa_runner.py**: local FastAPI TestClient runner
  exercising synthetic login, one-time OTP, role restrictions, mock Noleggio,
  refresh rotation and logout without binding a server port.
  Prints only PASS summary counts; no tokens, OTPs, emails or secrets.
- **backend/h0_lab/tests/test_h3_staging.py**: strict guard tests,
  six-table DDL/seed and API integration on disposable GitHub Actions
  PostgreSQL 17. A CI-only bridge simulates the private hostname,
  directing psycopg to the Actions ephemeral localhost service.
  The bridge exists **only in tests**, never in the adapter.

## H3-G.4-A explicitly does NOT do

- No Docker container, network, volume, DB schema or row written on Hostinger.
- No access to the already-running eccomi-hub-staging-pg17.
- No real CEO/manager profile, actual login, real OTP or mail sent.
- No calls to Supabase Cloud, Render, EDU, APP 2.0, EVS, POSTA or NOLEGGIO.
- No DNS update, endpoint exposure, production change or merge.
- No R2 write. R2 403 remains unresolved.
- No change to source H1 safeguard or the actual Render main app.

## CI acceptance and limitations

See the CURRENT head commit workflow results on PR #24. Historic H1
results are not sufficient for acceptance. Passing CI proves the new
adapter works with a **synthetic ephemeral** database; it does not
prove Hostinger network/container integration, email deliverability
or application parity. The H3 QA runner remains private/in-process.

## Hostinger current status, based on approved manual steps

- Docker internal network eccomi-hub-staging-net verified, no published DB port.
- PostgreSQL container eccomi-hub-staging-pg17 running with 1GiB RAM,
  1 CPU, dedicated volume eccomi-hub-staging-pgdata.
- Existing HUB database hub_staging currently has only the prior
  synthetic table public.hub_backup_test with two rows; no H3 schema
  or additional profiles applied by H3-G.4-A.
- Its local synthetic backup has passed an isolated pg_restore test.
- External offsite backup for real data is **not** certified.

## Separately authorized next phase: H3-G.4-B (NO-GO until approval)

1. Read-only preflight: current PR HEAD green; inspect docker ps,
   network membership, mounts, DB ports, resource limits and backups.
   Check the HUB-only hostname resolves only from a new staging runner
   placed in eccomi-hub-staging-net. No Docker socket mount.
2. Prepare a private, ephemeral QA runner container/image from the
   reviewed DRAFT code. Do NOT bind host ports or attach shared Docker
   networks. Use synthetic-only env flags and a generated H3 pepper.
   Secrets injected locally through a root-restricted file or Docker
   secret mechanism — never pasted in chat, GitHub or console logs.
3. Before any DDL, enforce read-only SQL current_database() =
   'hub_staging' AND current_user = 'hub_stage_admin' and zero
   H3 HUB user rows. Never target APP 2.0/EDU databases. Require
   explicit approval for first schema/seed execution.
4. Only then execute 001_postgres_target.sql, followed by
   002_h3_synthetic_seed.sql, with STOP on the first failure.
   The preexisting public.hub_backup_test must be preserved.
5. Run python -m backend.h0_lab.h3_qa_runner inside the private
   ephemeral QA runner. Confirm six tables, three synthetic profiles,
   API/OTP/session/role checks, no real mail, no real connectors.
6. Verify new backup of the synthetic staging DB and restore to a
   separate disposable instance; check isolation and rollback before
   any later data import.
7. Rollback: remove ONLY the H3-G.4-B QA runner container/image created
   for the test (with approval). Preserve existing staging DB and
   all other systems. Never auto-drop schema/volume/database.

**NO GO to real profiles, SMTP, public DNS or cutover.** Before H4
production or real data, require verified offsite backup/restore and
full API compatibility, SMTP deliverability, durable rate limits,
accurate identity mapping, source export and rollback.
