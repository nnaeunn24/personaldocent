begin;

-- Keep version 5 and all previous data separate from the approved CONTEXT cohort.
alter table public.participants
  add column context_text text,
  add column prepare_token uuid,
  add column prepare_started_at timestamptz,
  add column prepare_revision integer,
  drop constraint service_intent_requires_lock,
  add constraint service_intent_requires_lock check (
    service_intent is null or (
      survey_version in ('4', '4.1', '5', '6') and evaluation_locked_at is not null and status = 'completed'
    )
  ),
  add constraint survey_context_text_check check (
    context_text is null or (survey_version = '6' and consent_given and context_used
      and char_length(context_text) between 1 and 500)
  );

create or replace function public.survey_session(p_owner uuid, p_version text, p_mode text, p_action text, p_payload jsonb)
returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare
  participant public.participants%rowtype;
  block smallint[];
  selected_group smallint;
  d jsonb;
  shown jsonb;
  scores jsonb;
  timing jsonb;
begin
  if p_action = 'start' then
    insert into public.experiment_assignments(survey_version, study_mode)
    values (p_version, p_mode) on conflict do nothing;
    select remaining into block from public.experiment_assignments
      where survey_version = p_version and study_mode = p_mode for update;
  end if;
  select * into participant from public.participants
    where anonymous_auth_id = p_owner and survey_version = p_version and study_mode = p_mode for update;
  if not found then
    if p_action <> 'start' then return null; end if;
    if p_version in ('5', '6') then
      -- Read committed counts after obtaining the per-mode/version allocation row lock.
      select counts.group_id into selected_group
      from public.survey_group_counts(p_version, p_mode, clock_timestamp()) counts
      order by counts.completed + counts.active, counts.completed, random()
      limit 1;
    else
      if cardinality(block) = 0 then
        select array_agg(n::smallint order by random()) into block from generate_series(1,4) as g(n);
      end if;
      selected_group := block[1];
      update public.experiment_assignments set remaining = coalesce(block[2:4], '{}')
        where survey_version = p_version and study_mode = p_mode;
    end if;
    insert into public.participants(survey_version, study_mode, anonymous_auth_id, group_id, draft)
    values (p_version, p_mode, p_owner, selected_group, p_payload->'draft') returning * into participant;
  elsif p_action = 'start' and p_version in ('5', '6') and participant.status = 'in_progress' then
    update public.participants set last_activity_at = clock_timestamp()
      where participant_id = participant.participant_id returning * into participant;
  elsif p_action = 'claim_prepare' and p_version = '6' then
    if participant.status <> 'in_progress' or not participant.consent_given
        or participant.evaluation_locked_at is not null
        or participant.revision is distinct from (p_payload->>'revision')::integer
        or (participant.prepare_started_at > clock_timestamp() - interval '90 seconds'
            and participant.prepare_revision = participant.revision) then
      return '{"conflict":true}'::jsonb;
    end if;
    update public.participants
      set prepare_token = (p_payload->>'token')::uuid,
          prepare_started_at = clock_timestamp(), prepare_revision = participant.revision
      where participant_id = participant.participant_id;
    return '{"claimed":true}'::jsonb;
  elsif p_action in ('save','prepare','reveal','finish') and participant.status <> 'completed' then
    if participant.revision is distinct from (p_payload->>'revision')::integer then
      return '{"conflict":true}'::jsonb;
    end if;
    if p_version in ('4', '4.1', '5', '6') then
      if participant.evaluation_locked_at is not null then
        if p_action <> 'finish' or jsonb_typeof(p_payload->'service_intent') is distinct from 'number'
            or coalesce(p_payload->>'service_intent', '') !~ '^[1-7]$' then
          return '{"conflict":true}'::jsonb;
        end if;
        update public.participants set
          last_activity_at = clock_timestamp(),
          service_intent = (p_payload->>'service_intent')::smallint,
          revision = revision + 1, status = 'completed', completed_at = now(),
          total_duration_seconds = extract(epoch from now() - started_at)
        where participant_id = participant.participant_id returning * into participant;
        update public.evaluations set submitted_at = now()
          where participant_id = participant.participant_id;
        return to_jsonb(participant);
      end if;
      if p_action = 'finish' or (p_action = 'reveal' and (
          participant.draft->>'step' is distinct from 'final'
          or p_payload->'draft'->>'step' is distinct from 'intent'
      )) then
        return '{"conflict":true}'::jsonb;
      end if;
    elsif p_action = 'reveal' then
      return '{"conflict":true}'::jsonb;
    end if;
    if p_version = '6' and p_action = 'prepare' and (p_payload->>'context_text') is not null
        and (participant.prepare_token is null
             or participant.prepare_token is distinct from (p_payload->>'prepare_token')::uuid
             or participant.prepare_revision is distinct from participant.revision) then
      return '{"conflict":true}'::jsonb;
    end if;
    d := p_payload->'draft';
    update public.participants set
      last_activity_at = clock_timestamp(),
      draft = d, revision = revision + 1,
      evaluation_locked_at = case when p_action = 'reveal' then now() else evaluation_locked_at end,
      consent_given = (d->>'consent')::boolean, consent_version = d->>'consent_version',
      art_interest = (d->'pre'->>'art_interest')::smallint,
      museum_visit_frequency = d->'pre'->>'museum_visit_frequency',
      docent_experience = d->'pre'->>'docent_experience',
      bedroom_familiarity = d->'pre'->>'bedroom_familiarity',
      starry_night_familiarity = d->'pre'->>'starry_night_familiarity',
      why = d->'profile'->>'why', what = d->'profile'->>'what', how = d->'profile'->>'how',
      context_text = case when p_version = '6' and p_action = 'prepare' then p_payload->>'context_text' else context_text end,
      prepare_token = case when p_action = 'prepare' then null else prepare_token end,
      prepare_started_at = case when p_action = 'prepare' then null else prepare_started_at end,
      prepare_revision = case when p_action = 'prepare' then null else prepare_revision end,
      context_used = case when p_action = 'prepare' then (p_payload->>'context_used')::boolean else context_used end,
      presentations = case when p_action = 'prepare' then p_payload->'presentations' else presentations end,
      status = case when p_action = 'finish' then 'completed' else status end,
      completed_at = case when p_action = 'finish' then now() else completed_at end,
      total_duration_seconds = case when p_action = 'finish' then extract(epoch from now() - started_at) else total_duration_seconds end
    where participant_id = participant.participant_id returning * into participant;
    for shown in select value from jsonb_array_elements(participant.presentations) loop
      scores := d->'ratings'->(shown->>'explanation_label');
      if p_version in ('4', '4.1', '5', '6') then
        scores := scores - array['PU2', 'CON2', 'CON3', 'SAT2', 'SAT3', 'INT1', 'INT2', 'INT3'];
      end if;
      timing := d->'timings'->(shown->>'explanation_label');
      insert into public.evaluations (
        participant_id, presentation_order, explanation_label, artwork_id, condition, docent_id,
        docent_version, docent_text, docent_character_count, generation_method, generation_model,
        generation_status, fallback_used, generation_latency_ms,
        pp1,pp2,pp3,pu1,pu2,pu3,con1,con2,con3,sat1,sat2,sat3,int1,int2,int3,
        viewing_duration_seconds, evaluation_duration_seconds, submitted_at
      ) values (
        participant.participant_id, (shown->>'presentation_order')::smallint, shown->>'explanation_label',
        shown->>'artwork_id', shown->>'condition', shown->>'docent_id', shown->>'docent_version',
        shown->>'docent_text', (shown->>'docent_character_count')::int, shown->>'generation_method',
        shown->>'generation_model', shown->>'generation_status', (shown->>'fallback_used')::boolean,
        (shown->>'generation_latency_ms')::int,
        (scores->>'PP1')::smallint,(scores->>'PP2')::smallint,(scores->>'PP3')::smallint,
        (scores->>'PU1')::smallint,(scores->>'PU2')::smallint,(scores->>'PU3')::smallint,
        (scores->>'CON1')::smallint,(scores->>'CON2')::smallint,(scores->>'CON3')::smallint,
        (scores->>'SAT1')::smallint,(scores->>'SAT2')::smallint,(scores->>'SAT3')::smallint,
        (scores->>'INT1')::smallint,(scores->>'INT2')::smallint,(scores->>'INT3')::smallint,
        case when timing ? 'view_ended' and timing ? 'view_started'
          then greatest(0, ((timing->>'view_ended')::numeric - (timing->>'view_started')::numeric) / 1000) end,
        case when timing ? 'rating_ended' and timing ? 'rating_started'
          then greatest(0, ((timing->>'rating_ended')::numeric - (timing->>'rating_started')::numeric) / 1000) end,
        case when p_action = 'finish' then now() end
      ) on conflict (participant_id, presentation_order) do update set
        docent_id=excluded.docent_id,
        docent_version=excluded.docent_version,
        docent_text=excluded.docent_text,
        docent_character_count=excluded.docent_character_count,
        generation_method=excluded.generation_method,
        generation_model=excluded.generation_model,
        generation_status=excluded.generation_status,
        fallback_used=excluded.fallback_used,
        generation_latency_ms=excluded.generation_latency_ms,
        pp1=excluded.pp1,pp2=excluded.pp2,pp3=excluded.pp3,pu1=excluded.pu1,pu2=excluded.pu2,pu3=excluded.pu3,
        con1=excluded.con1,con2=excluded.con2,con3=excluded.con3,sat1=excluded.sat1,sat2=excluded.sat2,sat3=excluded.sat3,
        int1=excluded.int1,int2=excluded.int2,int3=excluded.int3,
        viewing_duration_seconds=excluded.viewing_duration_seconds,evaluation_duration_seconds=excluded.evaluation_duration_seconds,
        submitted_at=excluded.submitted_at;
    end loop;
    if p_action in ('finish', 'reveal') then
      insert into public.final_comparisons(participant_id, preferred_explanation, preferred_condition, preference_reason)
      select participant.participant_id, d->>'preferred', (
        select value->>'condition' from jsonb_array_elements(participant.presentations)
          where value->>'explanation_label' = d->>'preferred'
      ), d->>'reason';
    end if;
  end if;
  return to_jsonb(participant);
end;
$$;

create or replace view public.survey_export_long with (security_invoker = true) as
select
  p.survey_version, p.study_mode, p.group_id, p.status, p.consent_given, p.consent_version,
  p.art_interest, p.museum_visit_frequency, p.docent_experience, p.bedroom_familiarity,
  p.starry_night_familiarity, p.why, p.what, p.how, p.context_used,
  p.started_at, p.completed_at, p.total_duration_seconds,
  e.*, f.preferred_explanation, f.preferred_condition, f.preference_reason,
  (e.pp1 + e.pp2 + e.pp3) / 3.0 as pp_mean,
  case when p.survey_version in ('3', '4', '4.1', '5', '6') then (e.pu1 + e.pu3) / 2.0
       else (e.pu1 + e.pu2 + e.pu3) / 3.0 end as pu_mean,
  case when p.survey_version in ('4', '4.1', '5', '6') then e.con1::numeric
       when p.survey_version = '3' then (e.con1 + e.con2) / 2.0
       else (e.con1 + e.con2 + e.con3) / 3.0 end as con_mean,
  case when p.survey_version in ('4', '4.1', '5', '6') then e.sat1::numeric
       when p.survey_version = '3' then (e.sat1 + e.sat2) / 2.0
       else (e.sat1 + e.sat2 + e.sat3) / 3.0 end as sat_mean,
  case when p.survey_version in ('4', '4.1', '5', '6') then null
       when p.survey_version = '3' then (e.int1 + e.int3) / 2.0
       else (e.int1 + e.int2 + e.int3) / 3.0 end as int_mean,
  p.evaluation_locked_at,
  case when p.survey_version in ('4', '4.1', '5', '6') and e.condition = 'personalized' then p.service_intent end as personalized_service_intent,
  shown.value->>'generation_version' as generation_version,
  (shown.value->>'generation_api_calls')::integer as generation_api_calls,
  shown.value->>'context_status' as context_status,
  shown.value->>'fallback_reason' as fallback_reason,
  p.context_text, (p.context_text is not null) as context_entered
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
  p.fallback_reason as personalized_fallback_reason,
  x.context_text, (x.context_text is not null) as context_entered
from public.participants x
left join public.survey_export_long g on g.participant_id = x.participant_id and g.condition = 'general'
left join public.survey_export_long p on p.participant_id = x.participant_id and p.condition = 'personalized'
left join public.final_comparisons f on f.participant_id = x.participant_id;

commit;
