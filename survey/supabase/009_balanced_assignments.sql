begin;

-- Existing rows keep NULL. Known start/lock timestamps are used for historical activity.
alter table public.participants add column last_activity_at timestamptz;
alter table public.participants alter column last_activity_at set default clock_timestamp();

create index participants_assignment_scope_idx
  on public.participants(survey_version, study_mode, group_id);

-- Shared classification for assignment and the SQL Editor report.
create function public.survey_group_counts(p_version text, p_mode text, p_as_of timestamptz)
returns table(group_id smallint, assigned bigint, completed bigint, active bigint, inactive bigint)
language sql stable set search_path = public, pg_temp as $$
  select g.id::smallint, count(p.group_id),
    count(*) filter (where p.status = 'completed'),
    count(*) filter (where p.status = 'in_progress' and p.activity >= cutoff.at),
    count(*) filter (where p.status = 'in_progress' and p.activity < cutoff.at)
  from generate_series(1, 4) as g(id)
  cross join (select p_as_of - interval '30 minutes' as at) cutoff
  left join (
    select group_id, status, coalesce(last_activity_at, greatest(started_at, evaluation_locked_at)) as activity
    from public.participants
    where survey_version = p_version and study_mode = p_mode
  ) p on p.group_id = g.id
  group by g.id
$$;

revoke all on function public.survey_group_counts(text,text,timestamptz) from public, anon, authenticated;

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
    if p_version = '5' then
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
  elsif p_action = 'start' and p_version = '5' and participant.status = 'in_progress' then
    update public.participants set last_activity_at = clock_timestamp()
      where participant_id = participant.participant_id returning * into participant;
  elsif p_action in ('save','prepare','reveal','finish') and participant.status <> 'completed' then
    if participant.revision is distinct from (p_payload->>'revision')::integer then
      return '{"conflict":true}'::jsonb;
    end if;
    if p_version in ('4', '4.1', '5') then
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
      context_used = case when p_action = 'prepare' then (p_payload->>'context_used')::boolean else context_used end,
      presentations = case when p_action = 'prepare' then p_payload->'presentations' else presentations end,
      status = case when p_action = 'finish' then 'completed' else status end,
      completed_at = case when p_action = 'finish' then now() else completed_at end,
      total_duration_seconds = case when p_action = 'finish' then extract(epoch from now() - started_at) else total_duration_seconds end
    where participant_id = participant.participant_id returning * into participant;
    for shown in select value from jsonb_array_elements(participant.presentations) loop
      scores := d->'ratings'->(shown->>'explanation_label');
      if p_version in ('4', '4.1', '5') then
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

commit;
