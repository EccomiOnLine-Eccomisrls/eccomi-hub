-- H3-G.4-A SYNTHETIC SEED DESIGN. DO NOT EXECUTE ON HOSTINGER IN THIS STEP.
-- May only be applied to the separately approved hub_staging database in H3-G.4-B.
-- No actual ECCOMI people, accounts, identifiers or customer records.
-- Intentionally refuses an already populated HUB schema; no TRUNCATE/DELETE.
BEGIN;

DO $$
BEGIN
  IF current_database() <> 'hub_staging' OR current_user <> 'hub_stage_admin' THEN
    RAISE EXCEPTION 'STOP: not the private HUB staging database/role';
  END IF;
  IF to_regclass('hub_h0.hub_profiles') IS NULL
     OR to_regclass('hub_h0.hub_entries') IS NULL
     OR to_regclass('hub_h0.hub_evaluations') IS NULL
     OR to_regclass('hub_h0.hub_events') IS NULL
     OR to_regclass('hub_h0.hub_manager_delegations') IS NULL
     OR to_regclass('hub_h0.hub_project_plans') IS NULL THEN
    RAISE EXCEPTION 'STOP: six-table HUB schema not installed';
  END IF;
  IF EXISTS (SELECT 1 FROM hub_h0.hub_profiles)
     OR EXISTS (SELECT 1 FROM hub_h0.hub_entries)
     OR EXISTS (SELECT 1 FROM hub_h0.hub_evaluations)
     OR EXISTS (SELECT 1 FROM hub_h0.hub_events)
     OR EXISTS (SELECT 1 FROM hub_h0.hub_manager_delegations)
     OR EXISTS (SELECT 1 FROM hub_h0.hub_project_plans) THEN
    RAISE EXCEPTION 'STOP: refuses to seed a nonempty HUB dataset';
  END IF;
END $$;

INSERT INTO hub_h0.hub_profiles
  (user_id, email, full_name, role, ecosystem_keys, active)
VALUES
  ('00000000-0000-4000-8000-000000000101', 'ceo@h3.invalid', 'Synthetic CEO', 'ceo', ARRAY['ARCADE'], true),
  ('00000000-0000-4000-8000-000000000102', 'manager@h3.invalid', 'Synthetic Manager', 'manager', ARRAY['NOLEGGIO'], true),
  ('00000000-0000-4000-8000-000000000103', 'operator@h3.invalid', 'Synthetic Operator', 'operator', '{}'::text[], true);

INSERT INTO hub_h0.hub_entries
  (id, entry_type, name, customer_need, objective, dna_link, revenue_model,
   expected_costs, responsible, time_horizon_days, risks, created_by)
VALUES
  ('00000000-0000-4000-8000-000000000201', 'progetto', 'H3 synthetic entry',
   'Synthetic need only', 'Test API contracts', 'ECCOMI LAB', 'None', 0,
   'Synthetic CEO', 30, 'Nonproduction only',
   '00000000-0000-4000-8000-000000000101');

INSERT INTO hub_h0.hub_evaluations
  (entry_id, need_score, dna_score, revenue_score, feasibility_score,
   risk_control_score, total_score, traffic_light, evaluated_by)
VALUES
  ('00000000-0000-4000-8000-000000000201', 3, 3, 3, 3, 3, 60, 'Giallo',
   '00000000-0000-4000-8000-000000000101');

INSERT INTO hub_h0.hub_project_plans
  (entry_id, objective, owner, start_date, target_date, budget, planned_by)
VALUES
  ('00000000-0000-4000-8000-000000000201', 'Verify staging backend',
   'Synthetic CEO', '2027-01-01', '2027-01-31', 0,
   '00000000-0000-4000-8000-000000000101');

INSERT INTO hub_h0.hub_manager_delegations
  (user_id, ecosystem_key, permissions, updated_by)
VALUES
  ('00000000-0000-4000-8000-000000000102', 'NOLEGGIO',
   '{"read":true}'::jsonb,
   '00000000-0000-4000-8000-000000000101');

INSERT INTO hub_h0.hub_events
  (id, event_type, ecosystem, entity_type, entity_id, title, payload_json, actor_email)
VALUES
  ('h3-synthetic-event-001', 'staging_audit', 'ECCOMI_HUB',
   'project', 'h3-synthetic-entry', 'Synthetic H3 event',
   '{"synthetic":true}', 'ceo@h3.invalid');

COMMIT;
