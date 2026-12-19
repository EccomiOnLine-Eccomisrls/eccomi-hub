-- H0 MIGRATION TARGET DESIGN, NOT EXECUTED.
-- Requires a NEW, ISOLATED PostgreSQL database on an approved destination.
-- Never run against EDU, APP 2.0, EVS or ECCOMI HUB production.
-- Deployment/import authorization is a SEPARATE step.
--
-- Original auth.users FKs are deliberately remapped to local hub_profiles
-- identities with preserved UUIDs. STOP if any foreign key fails.

CREATE SCHEMA IF NOT EXISTS hub_h0;
REVOKE ALL ON SCHEMA hub_h0 FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA hub_h0 REVOKE ALL ON TABLES FROM PUBLIC;

CREATE TABLE IF NOT EXISTS hub_h0.hub_profiles (
  user_id uuid PRIMARY KEY,
  ec_id text UNIQUE,
  email text NOT NULL UNIQUE,
  full_name text NOT NULL,
  role text NOT NULL CHECK (role IN ('ceo','manager','operator')),
  ecosystem_keys text[] NOT NULL DEFAULT '{}'::text[],
  active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS hub_h0.hub_entries (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  entry_type text NOT NULL CHECK (entry_type IN ('ecosistema','servizio','progetto','idea')),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 160),
  customer_need text NOT NULL CHECK (length(btrim(customer_need))>0),
  objective text NOT NULL CHECK (length(btrim(objective))>0),
  dna_link text NOT NULL CHECK (length(btrim(dna_link))>0),
  revenue_model text NOT NULL CHECK (length(btrim(revenue_model))>0),
  expected_costs numeric NOT NULL DEFAULT 0 CHECK (expected_costs>=0),
  responsible text NOT NULL DEFAULT 'Sotto controllo CEO'
    CHECK (length(btrim(responsible))>0),
  time_horizon_days integer NOT NULL CHECK (time_horizon_days BETWEEN 1 AND 3650),
  risks text NOT NULL CHECK (length(btrim(risks))>0),
  status text NOT NULL DEFAULT 'Da valutare'
    CHECK (status IN ('Da valutare','Valutazione','Approvato','Progettazione',
                     'Test','Operativo','Sospeso','Chiuso','Archiviato')),
  created_by uuid NOT NULL REFERENCES hub_h0.hub_profiles(user_id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  archived_at timestamptz
);

CREATE TABLE IF NOT EXISTS hub_h0.hub_evaluations (
  entry_id uuid PRIMARY KEY REFERENCES hub_h0.hub_entries(id) ON DELETE CASCADE,
  need_score smallint NOT NULL CHECK (need_score BETWEEN 1 AND 5),
  dna_score smallint NOT NULL CHECK (dna_score BETWEEN 1 AND 5),
  revenue_score smallint NOT NULL CHECK (revenue_score BETWEEN 1 AND 5),
  feasibility_score smallint NOT NULL CHECK (feasibility_score BETWEEN 1 AND 5),
  risk_control_score smallint NOT NULL CHECK (risk_control_score BETWEEN 1 AND 5),
  total_score smallint NOT NULL CHECK (total_score BETWEEN 0 AND 100),
  traffic_light text NOT NULL CHECK (traffic_light IN ('Verde','Giallo','Rosso')),
  strengths text[] NOT NULL DEFAULT '{}'::text[],
  criticalities text[] NOT NULL DEFAULT '{}'::text[],
  conditions text[] NOT NULL DEFAULT '{}'::text[],
  analysis_source text NOT NULL DEFAULT 'hub_rules'
    CHECK (analysis_source IN ('hub_rules','openai')),
  analysis_model text,
  decision_state text NOT NULL DEFAULT 'Da decidere'
    CHECK (decision_state IN ('Da decidere','Dettagli richiesti','Approvato','Sospeso')),
  decision_note text,
  evaluated_by uuid NOT NULL REFERENCES hub_h0.hub_profiles(user_id),
  decided_by uuid REFERENCES hub_h0.hub_profiles(user_id),
  evaluated_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS hub_h0.hub_project_plans (
  entry_id uuid PRIMARY KEY REFERENCES hub_h0.hub_entries(id) ON DELETE CASCADE,
  objective text NOT NULL CHECK (length(btrim(objective))>0),
  owner text NOT NULL CHECK (length(btrim(owner))>0),
  start_date date NOT NULL,
  target_date date NOT NULL CHECK (target_date >= start_date),
  budget numeric NOT NULL DEFAULT 0 CHECK (budget>=0),
  tasks jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(tasks)='array'),
  kpis jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(kpis)='array'),
  conditions jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(conditions)='array'),
  plan_state text NOT NULL DEFAULT 'Attivo'
    CHECK (plan_state IN ('Attivo','Pronto per il test','In test')),
  planned_by uuid NOT NULL REFERENCES hub_h0.hub_profiles(user_id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS hub_h0.hub_manager_delegations (
  user_id uuid PRIMARY KEY REFERENCES hub_h0.hub_profiles(user_id) ON DELETE CASCADE,
  ecosystem_key text NOT NULL,
  permissions jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_by uuid REFERENCES hub_h0.hub_profiles(user_id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS hub_h0.hub_events (
  id text PRIMARY KEY,
  event_type text NOT NULL,
  ecosystem text NOT NULL DEFAULT 'ECCOMI_NOLEGGIO',
  entity_type text NOT NULL,
  entity_id text NOT NULL,
  title text NOT NULL,
  payload_json text NOT NULL DEFAULT '{}',
  actor_email text NOT NULL,
  created_at text NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Local OTP/session design for a future PostgreSQL adapter. No auth.users dependency.
CREATE TABLE IF NOT EXISTS hub_h0.h0_challenges (
  email text PRIMARY KEY REFERENCES hub_h0.hub_profiles(email),
  code_digest text NOT NULL,
  issued_at bigint NOT NULL,
  expires_at bigint NOT NULL,
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 5)
);

CREATE TABLE IF NOT EXISTS hub_h0.h0_sessions (
  access_digest text PRIMARY KEY,
  refresh_digest text NOT NULL UNIQUE,
  user_id uuid NOT NULL REFERENCES hub_h0.hub_profiles(user_id) ON DELETE CASCADE,
  access_expires_at bigint NOT NULL,
  refresh_expires_at bigint NOT NULL
);
CREATE INDEX IF NOT EXISTS h0_sessions_user_idx ON hub_h0.h0_sessions(user_id);

REVOKE ALL ON ALL TABLES IN SCHEMA hub_h0 FROM PUBLIC;
-- A dedicated least-privilege app role and GRANTs MUST be reviewed and
-- separately approved before any actual deployment. Do not expose this schema
-- through PostgREST, and never grant anon/authenticated direct table access.
