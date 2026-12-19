-- H0 READ-ONLY reference queries; never export or modify private data in H0.
-- Intended for an ADMINISTRATIVE, read-only review of the source project.
-- NO COPY, INSERT, UPDATE, DELETE, DDL, secrets or PII output.

SELECT 'hub_profiles' AS table_name, count(*) AS rows FROM public.hub_profiles
UNION ALL SELECT 'hub_entries', count(*) FROM public.hub_entries
UNION ALL SELECT 'hub_evaluations', count(*) FROM public.hub_evaluations
UNION ALL SELECT 'hub_events', count(*) FROM public.hub_events
UNION ALL SELECT 'hub_manager_delegations', count(*) FROM public.hub_manager_delegations
UNION ALL SELECT 'hub_project_plans', count(*) FROM public.hub_project_plans
ORDER BY table_name;

SELECT
 (SELECT count(*) FROM public.hub_entries e
  LEFT JOIN public.hub_profiles p ON p.user_id=e.created_by
  WHERE p.user_id IS NULL) AS entries_orphans,
 (SELECT count(*) FROM public.hub_evaluations e
  LEFT JOIN public.hub_profiles p ON p.user_id=e.evaluated_by
  WHERE p.user_id IS NULL) AS evaluations_orphans,
 (SELECT count(*) FROM public.hub_evaluations e
  LEFT JOIN public.hub_profiles p ON p.user_id=e.decided_by
  WHERE e.decided_by IS NOT NULL AND p.user_id IS NULL) AS decisions_orphans,
 (SELECT count(*) FROM public.hub_project_plans e
  LEFT JOIN public.hub_profiles p ON p.user_id=e.planned_by
  WHERE p.user_id IS NULL) AS plans_orphans,
 (SELECT count(*) FROM public.hub_manager_delegations e
  LEFT JOIN public.hub_profiles p ON p.user_id=e.updated_by
  WHERE e.updated_by IS NOT NULL AND p.user_id IS NULL) AS delegations_orphans;
