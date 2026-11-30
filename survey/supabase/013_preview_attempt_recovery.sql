begin;

create or replace function public.survey_attempt(p_owner uuid, p_version text, p_mode text, p_action text, p_payload jsonb)
returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare
  participant public.participants%rowtype;
  requested_id uuid := (p_payload->>'attempt_id')::uuid;
  result jsonb;
  snapshot jsonb;
  expected_presentations jsonb;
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
      update public.participants set attempt_id = requested_id,
        prepare_token = null, prepare_started_at = null, prepare_revision = null
        where participant_id = participant.participant_id returning * into participant;
    end if;
    return to_jsonb(participant);
  end if;
  if requested_id is null then return '{"conflict":true}'::jsonb; end if;
  if participant.attempt_id is distinct from requested_id then
    snapshot := participant.attempt_snapshot;
    select jsonb_agg(jsonb_build_object(
      'explanation_label', item->>'explanation_label',
      'artwork_id', item->>'artwork_id',
      'docent_text', item->>'docent_text'
    ) order by (item->>'presentation_order')::integer)
    into expected_presentations
    from jsonb_array_elements(coalesce(snapshot->'presentations', '[]'::jsonb)) as item;
    if p_action <> 'get' or participant.status <> 'in_progress'
        or snapshot is null
        or participant.revision is distinct from (p_payload->>'revision')::int
        or snapshot->>'fingerprint' is distinct from p_payload->>'preview_fingerprint'
        or snapshot->>'profile_fingerprint' is distinct from p_payload->>'preview_profile_fingerprint'
        or expected_presentations is distinct from p_payload->'preview_presentations' then
      return '{"conflict":true}'::jsonb;
    end if;
    update public.participants set attempt_id = requested_id,
      prepare_token = null, prepare_started_at = null, prepare_revision = null
      where participant_id = participant.participant_id returning * into participant;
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

commit;
