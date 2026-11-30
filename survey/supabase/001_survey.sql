begin;

create table public.experiment_assignments (
  survey_version text not null,
  study_mode text not null check (study_mode in ('pilot', 'research')),
  remaining smallint[] not null default '{}',
  primary key (survey_version, study_mode)
);

create table public.participants (
  participant_id uuid primary key default gen_random_uuid(),
  anonymous_auth_id uuid not null references auth.users(id),
  survey_version text not null,
  study_mode text not null check (study_mode in ('pilot', 'research')),
  group_id smallint not null check (group_id between 1 and 4),
  consent_given boolean not null default false,
  consent_version text,
  art_interest smallint check (art_interest between 1 and 7),
  museum_visit_frequency text,
  docent_experience text,
  bedroom_familiarity text,
  starry_night_familiarity text,
  why text,
  what text,
  how text,
  context_used boolean not null default false,
  status text not null default 'in_progress' check (status in ('in_progress', 'completed')),
  started_at timestamptz not null default now(),
  completed_at timestamptz,
  total_duration_seconds numeric,
  revision integer not null default 0,
  draft jsonb not null,
  presentations jsonb not null default '[]',
  unique (anonymous_auth_id, survey_version, study_mode)
);

create domain public.survey_score as smallint check (value between 1 and 7);

create table public.evaluations (
  evaluation_id uuid primary key default gen_random_uuid(),
  participant_id uuid not null references public.participants(participant_id),
  presentation_order smallint not null check (presentation_order in (1,2)),
  explanation_label text not null check (explanation_label in ('A','B')),
  artwork_id text not null check (artwork_id in ('bedroom','starry_night')),
  condition text not null check (condition in ('general','personalized')),
  docent_id text not null,
  docent_version text not null,
  docent_text text not null,
  docent_character_count integer not null,
  generation_method text not null,
  generation_model text,
  generation_status text not null,
  fallback_used boolean not null,
  generation_latency_ms integer,
  pp1 public.survey_score, pp2 public.survey_score, pp3 public.survey_score,
  pu1 public.survey_score, pu2 public.survey_score, pu3 public.survey_score,
  con1 public.survey_score, con2 public.survey_score, con3 public.survey_score,
  sat1 public.survey_score, sat2 public.survey_score, sat3 public.survey_score,
  int1 public.survey_score, int2 public.survey_score, int3 public.survey_score,
  viewing_duration_seconds numeric,
  evaluation_duration_seconds numeric,
  created_at timestamptz not null default now(),
  submitted_at timestamptz,
  unique (participant_id, presentation_order),
  unique (participant_id, condition)
);

create table public.final_comparisons (
  participant_id uuid primary key references public.participants(participant_id),
  preferred_explanation text not null check (preferred_explanation in ('A','B','similar')),
  preferred_condition text check (preferred_condition in ('general','personalized')),
  preference_reason text not null,
  submitted_at timestamptz not null default now()
);

alter table public.experiment_assignments enable row level security;
alter table public.participants enable row level security;
alter table public.evaluations enable row level security;
alter table public.final_comparisons enable row level security;
revoke all on public.experiment_assignments, public.participants, public.evaluations, public.final_comparisons from anon, authenticated;

create function public.survey_session(p_owner uuid, p_version text, p_mode text, p_action text, p_payload jsonb)
returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare
  participant public.participants%rowtype;
  block smallint[];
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
    if cardinality(block) = 0 then
      select array_agg(n::smallint order by random()) into block from generate_series(1,4) as g(n);
    end if;
    insert into public.participants(anonymous_auth_id, survey_version, study_mode, group_id, draft)
    values (p_owner, p_version, p_mode, block[1], p_payload->'draft') returning * into participant;
    update public.experiment_assignments set remaining = coalesce(block[2:4], '{}')
      where survey_version = p_version and study_mode = p_mode;
  elsif p_action in ('save','prepare','finish') and participant.status <> 'completed' then
    if participant.revision <> (p_payload->>'revision')::integer then
      return '{"conflict":true}'::jsonb;
    end if;
    d := p_payload->'draft';
    update public.participants set
      draft = d, revision = revision + 1,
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
        pp1=excluded.pp1,pp2=excluded.pp2,pp3=excluded.pp3,pu1=excluded.pu1,pu2=excluded.pu2,pu3=excluded.pu3,
        con1=excluded.con1,con2=excluded.con2,con3=excluded.con3,sat1=excluded.sat1,sat2=excluded.sat2,sat3=excluded.sat3,
        int1=excluded.int1,int2=excluded.int2,int3=excluded.int3,
        viewing_duration_seconds=excluded.viewing_duration_seconds,evaluation_duration_seconds=excluded.evaluation_duration_seconds,
        submitted_at=excluded.submitted_at;
    end loop;
    if p_action = 'finish' then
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

revoke all on function public.survey_session(uuid,text,text,text,jsonb) from public, anon, authenticated;
grant execute on function public.survey_session(uuid,text,text,text,jsonb) to service_role;
commit;
