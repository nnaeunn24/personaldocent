-- Run in Supabase SQL Editor after migration 009. Change the version if needed.
with settings as (
  select '5'::text as survey_version, statement_timestamp() as checked_at
), modes(study_mode) as (
  values ('pilot'::text), ('research'::text)
)
select
  s.survey_version,
  m.study_mode,
  'G' || g.group_id as experiment_group,
  g.assigned as assigned_participants,
  g.completed as completed_participants,
  g.active as active_participants,
  g.inactive as inactive_participants,
  coalesce(round(100.0 * g.completed / nullif(g.assigned, 0), 1), 0.0) as completion_rate_pct
from settings s
cross join modes m
cross join lateral public.survey_group_counts(s.survey_version, m.study_mode, s.checked_at) g
order by m.study_mode, g.group_id;
