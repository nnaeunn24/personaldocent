begin;

alter table public.participants
  drop constraint service_intent_requires_lock,
  add constraint service_intent_requires_lock check (
    service_intent is null or (
      survey_version in ('4', '4.1', '5', '6', '7', '8')
      and evaluation_locked_at is not null and status = 'completed'
    )
  ),
  drop constraint survey_context_text_check,
  add constraint survey_context_text_check check (
    context_text is null or (survey_version in ('6', '8') and consent_given and context_used
      and char_length(context_text) between 1 and 500)
  ),
  add constraint survey_v7_hosted_no_context check (
    survey_version <> '7' or study_mode = 'development' or (
      not context_used and draft->>'step' is distinct from 'context'
    )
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
    if p_version in ('5', '6', '7', '8') then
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
  elsif p_action = 'start' and p_version in ('5', '6', '7', '8') and participant.status = 'in_progress' then
    update public.participants set last_activity_at = clock_timestamp()
      where participant_id = participant.participant_id returning * into participant;
  elsif p_action = 'claim_prepare' and p_version in ('6', '8') then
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
    if p_version in ('4', '4.1', '5', '6', '7', '8') then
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
    if p_version in ('6', '8') and p_action = 'prepare' and (p_payload->>'context_text') is not null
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
      context_text = case when p_version = '8' and p_action = 'prepare' then p_payload->>'context_text' else context_text end,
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
      if p_version in ('7', '8') then
        scores := scores - array['PU2', 'PU3', 'CON2', 'CON3', 'SAT2', 'SAT3', 'INT1', 'INT2', 'INT3'];
      elsif p_version in ('4', '4.1', '5', '6') then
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

create or replace function public.survey_attempt(p_owner uuid, p_version text, p_mode text, p_action text, p_payload jsonb)
returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare
  participant public.participants%rowtype;
  requested_id uuid := (p_payload->>'attempt_id')::uuid;
  result jsonb;
  snapshot jsonb;
begin
  if p_action = 'open' then
    perform public.survey_session(p_owner, p_version, p_mode, 'start', jsonb_build_object('draft', p_payload->'draft'));
  end if;
  select * into participant from public.participants
    where anonymous_auth_id = p_owner and survey_version = p_version and study_mode = p_mode
    for update;
  if not found then return null; end if;
  if p_action = 'open' then
    if participant.status <> 'completed' and participant.attempt_id is distinct from requested_id then
      update public.participants set attempt_id = requested_id, attempt_snapshot = null,
        prepare_token = null, prepare_started_at = null, prepare_revision = null
        where participant_id = participant.participant_id returning * into participant;
    end if;
    return to_jsonb(participant);
  end if;
  if requested_id is null or participant.attempt_id is distinct from requested_id then
    return '{"conflict":true}'::jsonb;
  end if;
  if p_action = 'get' or participant.status = 'completed' then return to_jsonb(participant); end if;
  if participant.revision is distinct from (p_payload->>'revision')::int then
    return '{"conflict":true}'::jsonb;
  end if;
  if p_action = 'claim' then
    if participant.prepare_started_at > clock_timestamp() - interval '75 seconds'
      and participant.prepare_revision = participant.revision then
      return '{"conflict":true}'::jsonb;
    end if;
    update public.participants set prepare_token = (p_payload->>'token')::uuid,
      prepare_started_at = clock_timestamp(), prepare_revision = revision
      where participant_id = participant.participant_id;
    return '{"claimed":true}'::jsonb;
  end if;
  if p_action = 'prepared' then
    if participant.prepare_token is null
        or participant.prepare_token is distinct from (p_payload->>'token')::uuid then
      return '{"conflict":true}'::jsonb;
    end if;
    update public.participants set attempt_snapshot = p_payload->'snapshot', revision = revision + 1,
      last_activity_at = clock_timestamp(), prepare_token = null, prepare_started_at = null, prepare_revision = null
      where participant_id = participant.participant_id returning * into participant;
    return to_jsonb(participant);
  end if;
  if p_action <> 'submit' then return '{"conflict":true}'::jsonb; end if;
  snapshot := participant.attempt_snapshot;
  if snapshot is null or snapshot->>'fingerprint' is distinct from p_payload->>'fingerprint'
      or jsonb_array_length(snapshot->'presentations') is distinct from 2 then
    return '{"conflict":true}'::jsonb;
  end if;

  delete from public.final_comparisons where participant_id = participant.participant_id;
  update public.participants set presentations = snapshot->'presentations',
    draft = jsonb_set(draft, '{step}', '"final"'), evaluation_locked_at = null,
    context_text = null, context_used = (snapshot->>'context_used')::boolean
    where participant_id = participant.participant_id;

  result := public.survey_session(p_owner, p_version, p_mode, 'reveal', jsonb_build_object(
    'revision', participant.revision, 'draft', jsonb_set(p_payload->'draft', '{step}', '"intent"')
  ));
  if (result->>'revision')::int is distinct from participant.revision + 1 then
    raise exception 'Survey submission could not lock evaluations';
  end if;
  if p_version = '8' then
    update public.participants set context_text = p_payload->>'context_text'
      where participant_id = participant.participant_id;
  end if;
  result := public.survey_session(p_owner, p_version, p_mode, 'finish', jsonb_build_object(
    'revision', participant.revision + 1, 'service_intent', p_payload->'service_intent'
  ));
  if result->>'status' is distinct from 'completed' then
    raise exception 'Survey submission could not complete';
  end if;
  update public.participants set attempt_snapshot = null
    where participant_id = participant.participant_id returning * into participant;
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
  case
    when p.survey_version in ('3', '4', '4.1', '5', '6') then (e.pu1 + e.pu3) / 2.0
    when p.survey_version in ('7', '8') then e.pu1::numeric
    else (e.pu1 + e.pu2 + e.pu3) / 3.0
  end as pu_mean,
  case when p.survey_version in ('4', '4.1', '5', '6', '7', '8') then e.con1::numeric
       when p.survey_version = '3' then (e.con1 + e.con2) / 2.0
       else (e.con1 + e.con2 + e.con3) / 3.0 end as con_mean,
  case when p.survey_version in ('4', '4.1', '5', '6', '7', '8') then e.sat1::numeric
       when p.survey_version = '3' then (e.sat1 + e.sat2) / 2.0
       else (e.sat1 + e.sat2 + e.sat3) / 3.0 end as sat_mean,
  case when p.survey_version in ('4', '4.1', '5', '6', '7', '8') then null
       when p.survey_version = '3' then (e.int1 + e.int3) / 2.0
       else (e.int1 + e.int2 + e.int3) / 3.0 end as int_mean,
  p.evaluation_locked_at,
  case when p.survey_version in ('4', '4.1', '5', '6', '7', '8') and e.condition = 'personalized'
       then p.service_intent end as personalized_service_intent,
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

commit;
