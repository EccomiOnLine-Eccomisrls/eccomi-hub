# H1 — Hostinger preparation package (REVIEW ONLY, NOT DEPLOYABLE)

**Absolute prohibition in H1:** no connection/write to Hostinger/Coolify,
no production PostgreSQL/EDU/APP modifications, no DNS, no Render deploy,
no service switching, no live email sending.

## Proposed H2 architecture (requires new user approval)

1. New dedicated private PostgreSQL database for HUB. NEVER use shared
   EDU DB or APP 2.0 DB; do not bind production storage or network volumes.
2. New isolated HUB API candidate with its own secrets and SMTP provider,
   no public route until verified behind HTTPS.
3. Keep existing Render HUB UI/API active and unchanged throughout tests.
4. Only after backup/restore and end-to-end testing may further explicit
   approval authorize switching the authentication/backend destination.
5. Keep source Supabase HUB Cloud project and Render resources as rollback.

## Resources

The Hostinger screenshot from 19 Dec showed around 14% CPU utilization
and 35% RAM utilization during its displayed sample, with about 33 GB of
200 GB disk used. These are NOT per-container peak measurements.
Hostinger CLI/Coolify is not connected here. Check fresh RAM, disk,
docker stats, reservations and backups BEFORE provisioning.

## H1 lab configuration — no real values or keys

| Setting | H1 requirement | H2 review |
|---|---|---|
| H1_LAB_ONLY | Must equal 1 | Dedicated production adapter review |
| H1_TEST_PG_DSN | Only explicit loopback host | Private DB DNS and network separately approved |
| H1 OTP pepper | Synthetic 32+ chars | ECCOMI Vault secret |
| SMTP host and port | No external SMTP in H1 tests | Verify existing authorized SMTP provider |
| SMTP username/password | Unused synthetic placeholders only | Secret store, never GitHub or frontend |
| SMTP from address | Synthetic fixture | Verify SPF/DKIM/DMARC and sending identity |
| CORS/HTTPS | localhost only | Dedicated approved HUB HTTPS endpoint |
| POSTA / NOLEGGIO | Synthetic local responses | Separate read-only integration tests |
| Supabase Cloud | No connection in H1 | Six-table consistent export once separately approved |

No executable compose or deployment configuration is supplied deliberately:
the H1 app has hard loopback and .invalid guards. Compose should be authored
only under H2 after actual inventory of occupied ports, networks, CPU,
memory, backup locations, secrets and intended DNS.

## H2 acceptance gates

- Read-only live Coolify inventory; avoid touching EDU/APP/EVS.
- Verify backup and RESTORE of source/destination data.
- New isolated network, DB and volumes; no shared auth tables.
- Validate DB schema, six-table migration, row counts/checksums.
- Verify real email transport with an approved test identity.
- IP rate limits, lockout, cooldown and email provider quotas.
- Session expiry, refresh rotation, revocation and role invariants.
- Correct UI routes: CEO Dashboard, New Entry, approved decision flow,
  planning, manager rights and Posta/Noleggio summaries.
- Migrate evaluation scoring algorithm without changing business rules.
- Original Render frontend/backend and domains remain unchanged.
- Demonstrate rollback and STOP in case of any failed test.

## STOP triggers

Any inability to prove isolation, backups/restore, correct old-to-new user
binding, email delivery, full API parity or capacity => NO GO to cutover.

This document authorizes nothing and does not execute commands.
