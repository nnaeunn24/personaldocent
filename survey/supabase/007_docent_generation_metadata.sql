begin;

-- Use the presentation snapshot already saved alongside each evaluation.
create or replace view public.survey_export_long with (security_invoker = true) as
select
  p.survey_version, p.study_mode, p.group_id, p.status, p.consent_given, p.consent_version,
  p.art_interest, p.museum_visit_frequency, p.docent_experience, p.bedroom_familiarity,
  p.starry_night_familiarity, p.why, p.what, p.how, p.context_used,
  p.started_at, p.completed_at, p.total_duration_seconds,
  e.*, f.preferred_explanation, f.preferred_condition, f.preference_reason,
  (e.pp1 + e.pp2 + e.pp3) / 3.0 as pp_mean,
  case when p.survey_version in ('3', '4', '4.1') then (e.pu1 + e.pu3) / 2.0
       else (e.pu1 + e.pu2 + e.pu3) / 3.0 end as pu_mean,
  case when p.survey_version in ('4', '4.1') then e.con1::numeric
       when p.survey_version = '3' then (e.con1 + e.con2) / 2.0
       else (e.con1 + e.con2 + e.con3) / 3.0 end as con_mean,
  case when p.survey_version in ('4', '4.1') then e.sat1::numeric
       when p.survey_version = '3' then (e.sat1 + e.sat2) / 2.0
       else (e.sat1 + e.sat2 + e.sat3) / 3.0 end as sat_mean,
  case when p.survey_version in ('4', '4.1') then null
       when p.survey_version = '3' then (e.int1 + e.int3) / 2.0
       else (e.int1 + e.int2 + e.int3) / 3.0 end as int_mean,
  p.evaluation_locked_at,
  case when p.survey_version in ('4', '4.1') and e.condition = 'personalized' then p.service_intent end as personalized_service_intent,
  shown.value->>'generation_version' as generation_version,
  (shown.value->>'generation_api_calls')::integer as generation_api_calls,
  shown.value->>'context_status' as context_status,
  shown.value->>'fallback_reason' as fallback_reason
from public.evaluations e
join public.participants p using (participant_id)
left join public.final_comparisons f using (participant_id)
left join lateral (
  select value from jsonb_array_elements(p.presentations)
  where value->>'presentation_order' = e.presentation_order::text
  limit 1
) shown on true;

create or replace view public.survey_export_wide with (security_invoker = true) as
select
  x.participant_id, x.survey_version, x.study_mode, x.group_id, x.status, x.consent_given, x.consent_version,
  x.art_interest, x.museum_visit_frequency, x.docent_experience, x.bedroom_familiarity,
  x.starry_night_familiarity, x.why, x.what, x.how, x.context_used,
  x.started_at, x.completed_at, x.total_duration_seconds,
  f.preferred_explanation, f.preferred_condition, f.preference_reason,
  g.presentation_order as general_presentation_order,
  g.explanation_label as general_explanation_label,
  g.artwork_id as general_artwork_id,
  g.docent_id as general_docent_id,
  g.docent_version as general_docent_version,
  g.docent_text as general_docent_text,
  g.docent_character_count as general_docent_character_count,
  g.generation_method as general_generation_method,
  g.generation_model as general_generation_model,
  g.generation_status as general_generation_status,
  g.fallback_used as general_fallback_used,
  g.generation_latency_ms as general_generation_latency_ms,
  g.viewing_duration_seconds as general_viewing_duration_seconds,
  g.evaluation_duration_seconds as general_evaluation_duration_seconds,
  g.pp1 as general_pp1,
  g.pp2 as general_pp2,
  g.pp3 as general_pp3,
  g.pu1 as general_pu1,
  g.pu2 as general_pu2,
  g.pu3 as general_pu3,
  g.con1 as general_con1,
  g.con2 as general_con2,
  g.con3 as general_con3,
  g.sat1 as general_sat1,
  g.sat2 as general_sat2,
  g.sat3 as general_sat3,
  g.int1 as general_int1,
  g.int2 as general_int2,
  g.int3 as general_int3,
  g.pp_mean as general_pp_mean,
  g.pu_mean as general_pu_mean,
  g.con_mean as general_con_mean,
  g.sat_mean as general_sat_mean,
  g.int_mean as general_int_mean,
  p.presentation_order as personalized_presentation_order,
  p.explanation_label as personalized_explanation_label,
  p.artwork_id as personalized_artwork_id,
  p.docent_id as personalized_docent_id,
  p.docent_version as personalized_docent_version,
  p.docent_text as personalized_docent_text,
  p.docent_character_count as personalized_docent_character_count,
  p.generation_method as personalized_generation_method,
  p.generation_model as personalized_generation_model,
  p.generation_status as personalized_generation_status,
  p.fallback_used as personalized_fallback_used,
  p.generation_latency_ms as personalized_generation_latency_ms,
  p.viewing_duration_seconds as personalized_viewing_duration_seconds,
  p.evaluation_duration_seconds as personalized_evaluation_duration_seconds,
  p.pp1 as personalized_pp1,
  p.pp2 as personalized_pp2,
  p.pp3 as personalized_pp3,
  p.pu1 as personalized_pu1,
  p.pu2 as personalized_pu2,
  p.pu3 as personalized_pu3,
  p.con1 as personalized_con1,
  p.con2 as personalized_con2,
  p.con3 as personalized_con3,
  p.sat1 as personalized_sat1,
  p.sat2 as personalized_sat2,
  p.sat3 as personalized_sat3,
  p.int1 as personalized_int1,
  p.int2 as personalized_int2,
  p.int3 as personalized_int3,
  p.pp_mean as personalized_pp_mean,
  p.pu_mean as personalized_pu_mean,
  p.con_mean as personalized_con_mean,
  p.sat_mean as personalized_sat_mean,
  p.int_mean as personalized_int_mean,
  x.evaluation_locked_at, p.personalized_service_intent,
  p.generation_version as personalized_generation_version,
  p.generation_api_calls as personalized_generation_api_calls,
  p.context_status as personalized_context_status,
  p.fallback_reason as personalized_fallback_reason
from public.participants x
left join public.survey_export_long g on g.participant_id = x.participant_id and g.condition = 'general'
left join public.survey_export_long p on p.participant_id = x.participant_id and p.condition = 'personalized'
left join public.final_comparisons f on f.participant_id = x.participant_id;

commit;
