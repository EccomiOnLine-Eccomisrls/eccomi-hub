# H0 — Production migration plan (NOT EXECUTED)

## Source snapshot (read-only audit, 19 Dec 2026)

Supabase project \`ECCOMI HUB\` contains 6 HUB-specific tables:
- hub_profiles: **2** rows
- hub_entries: **1** row
- hub_evaluations: **1** row
- hub_events: **243** rows
- hub_manager_delegations: **1** row
- hub_project_plans: **1** row

Total: 249 rows (247 excluding the two profiles). The five inspected
identity-relationship orphan checks currently return zero. **These numbers
are NOT a portable backup, consistency snapshot, or proof of recovery.**

The project also contains **EDU**, Noleggio and other tables/functions. Those
are STRICTLY OUT OF SCOPE.

## Migration identity mapping

Existing source \`hub_profiles.user_id\`, \`hub_entries.created_by\`,
\`hub_evaluations.evaluated_by/decided_by\`,
\`hub_project_plans.planned_by\`,
\`hub_manager_delegations.user_id/updated_by\` reference Supabase
\`auth.users\` (directly or through \`hub_profiles\`).

In the private target schema, preserve the original HUB UUIDs and link them
to \`hub_h0.hub_profiles\` instead. Do NOT copy Supabase password hashes,
\`auth.users\`, tokens, session cookies or EDU identity tables. Users must
complete a new, separately approved authentication enrollment.

**STOP** when a source identity is not represented by a HUB profile. Do not
silently drop FKs, insert dummy principals or grant CEO permissions.

## Future authorized sequence (not started)

1. Confirm backups and a recovery plan for source and destination; verify
   target disk, CPU, RAM, free resources and data retention.
2. Provision an isolated **new** database with no credentials or network
   access shared with EDU/APP 2.0. Review pg_hba/firewall/permissions.
3. Validate the target schema and fail-closed auth in a disposable local lab.
   Never apply DDL to the current Supabase Cloud project.
4. Obtain an authorized, point-in-time **consistent** export of six HUB
   tables only; record source commit/watermark, row counts, SHA-256 per
   artifact, foreign key relationships, and source schema checksum.
5. On isolated destination import in order:
   hub_profiles -> hub_entries -> hub_evaluations -> hub_project_plans
   -> hub_manager_delegations -> hub_events.
   Preserve UUIDs, timestamps, text[], JSONB, NULL values and indexes.
6. Verify all counts, checksums, foreign keys, delegated rights, RLS/ACL,
   list/create/evaluate/approve flows and **real SMTP OTP** independently.
   No access should be granted to a profile not in hub_profiles.
7. Only after a **separate, explicit approval**, configure an isolated
   staging backend against the new DB with an opt-in adapter. Verify browser
   and iPad flows and integrations against read-only mocks first.
8. With an approved change window: freeze HUB writes for final sync,
   backup source+target, validate delta, switch backend auth source, run
   E2E CEO tests. On failure roll back the backend and preserve original
   Supabase Cloud; never weaken authentication.
9. Keep Render frontend/backend and original data intact until explicit
   approval to decommission them. Do not merge this PR automatically.

## Security / blockers

- Supabase Cloud REST/Auth currently returns 402 when quota is restricted.
  SQL inventory is accessible, but Storage files cannot be assumed
  downloadable. This lab does not claim to resolve that restriction.
- Source project also hosts 65 EDU-specific tables and EDU Edge Functions.
  Any migration of those is FORBIDDEN in H0.
- Real OTP sending is not wired; the in-memory sink is test-only.
- No PostgreSQL production adapter is deployed or tested; target DDL is
  a specification, not proof.
- Hostinger/Coolify live access and backups have NOT been verified here.
- The production HUB contract includes approval/evaluation/planning flows
  beyond this first synthetic auth smoke test.
- The first login cutover invalidates old Supabase JWT/session semantics:
  user account binding, revocation and UI refresh behavior need a formal
  end-to-end migration decision.

## Rollback

Before any approved future cutover, retain the original Render services
and original Supabase database unmodified; use a feature switch to select
the old backend, re-test OTP, and reconcile writes from the change window.
No synthetic state is copied into production.
