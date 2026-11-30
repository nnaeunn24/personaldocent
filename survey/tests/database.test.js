import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
import test from 'node:test';
import { PGlite } from '@electric-sql/pglite';

const questionCodes = ['PP', 'PU', 'CON', 'SAT', 'INT'].flatMap(scale => [1, 2, 3].map(i => scale + i));

test('PostgreSQL migration allocates balanced blocks and stores private, immutable completed responses', async () => {
  const db = await PGlite.create();
  try {
    await db.exec('create role anon; create role authenticated; create role service_role; create schema auth; create table auth.users(id uuid primary key);');
    for (const file of ['001_survey.sql', '002_exports.sql']) {
      await db.exec(await readFile(new URL(`../supabase/${file}`, import.meta.url), 'utf8'));
    }
    const ids = (await db.query('insert into auth.users select gen_random_uuid() from generate_series(1,8) returning id')).rows.map(row => row.id);
    const call = async (owner, action, payload = {}, mode = 'research', version = '1') => (await db.query(
      'select public.survey_session($1, $2, $3, $4, $5) as response', [owner, version, mode, action, payload],
    )).rows[0].response;
    const score = Object.fromEntries(questionCodes.map(code => [code, 5]));
    const draft = {
      consent: true, consent_version: 'test', pre: { art_interest: 6, bedroom_familiarity: 'yes', starry_night_familiarity: 'no' }, profile: { why: 'SOCIAL', what: 'MEANING', how: 'BASIC' },
      ratings: { A: score, B: score }, timings: { A: { view_started: 1000, view_ended: 4000 }, B: {} },
      preferred: 'B', reason: '응답 예시',
    };
    const groups = [];
    for (const id of ids) groups.push((await call(id, 'start', { draft })).group_id);
    assert.equal(new Set(groups.slice(0, 4)).size, 4);
    assert.equal(new Set(groups.slice(4)).size, 4);
    const participant = await call(ids[0], 'start', { draft });
    assert.equal(participant.group_id, groups[0]);
    const pilot = await call(ids[0], 'start', { draft }, 'pilot');
    assert.notEqual(participant.participant_id, pilot.participant_id);
    const presentations = ['general', 'personalized'].map((condition, i) => ({
      presentation_order: i + 1, explanation_label: 'AB'[i], artwork_id: i ? 'starry_night' : 'bedroom',
      condition, docent_id: `test-${i}`, docent_text: `설명 ${i}`, docent_version: '1', docent_character_count: 4,
      generation_method: 'json', generation_status: 'not_requested', fallback_used: false,
    }));
    await call(ids[0], 'prepare', { draft, revision: 0, presentations, context_used: false });
    assert.deepEqual(await call(ids[0], 'save', { draft, revision: 0 }), { conflict: true });
    const completed = await call(ids[0], 'finish', { draft, revision: 1 });
    assert.equal(completed.status, 'completed');
    const duplicate = await call(ids[0], 'finish', { draft: { ...draft, reason: '덮어쓰기' }, revision: 1 });
    assert.equal(duplicate.draft.reason, draft.reason);
    const { rows: long } = await db.query("select * from survey_export_long where status='completed' order by presentation_order");
    assert.equal(long.length, 2);
    assert.equal(Number(long[0].viewing_duration_seconds), 3);
    assert.equal(Number(long[0].pp_mean), 5);
    assert.equal(long[0].preferred_condition, 'personalized');
    const { rows: wide } = await db.query("select * from survey_export_wide where status='completed'");
    assert.equal(wide.length, 1);
    assert.equal(wide[0].general_pp1, 5);
    assert.equal(wide[0].personalized_int3, 5);
    assert.equal(wide[0].general_docent_text, '설명 0');
    await db.exec(await readFile(new URL('../supabase/003_optional_preference_reason.sql', import.meta.url), 'utf8'));
    for (const [owner, reason] of [[ids[0], ''], [ids[1], null]]) {
      const revised = { ...draft, pre: { art_interest: 6 }, reason };
      const start = await call(owner, 'start', { draft: revised }, 'research', '2');
      assert.notEqual(start.participant_id, participant.participant_id);
      await call(owner, 'prepare', { draft: revised, revision: 0, presentations, context_used: false }, 'research', '2');
      assert.equal((await call(owner, 'finish', { draft: revised, revision: 1 }, 'research', '2')).status, 'completed');
    }
    const revisedWide = (await db.query("select * from survey_export_wide where survey_version='2'")).rows;
    assert.equal(revisedWide.length, 2);
    assert.deepEqual(new Set(revisedWide.map(row => row.preference_reason)), new Set(['', null]));
    assert.ok(revisedWide.every(row => row.bedroom_familiarity === null && row.starry_night_familiarity === null));
    const originalWide = (await db.query("select * from survey_export_wide where survey_version='1' and status='completed'")).rows;
    assert.equal(originalWide[0].bedroom_familiarity, 'yes');
    assert.equal(originalWide[0].starry_night_familiarity, 'no');
    assert.equal(originalWide[0].preference_reason, draft.reason);
    await db.exec(await readFile(new URL('../supabase/004_survey_v3.sql', import.meta.url), 'utf8'));
    const v3Scores = { PP1: 1, PP2: 3, PP3: 5, PU1: 2, PU3: 4, CON1: 3, CON2: 5, SAT1: 4, SAT2: 6, INT1: 5, INT3: 7 };
    const v3 = { ...draft, pre: undefined, ratings: { A: v3Scores, B: v3Scores }, reason: '' };
    await call(ids[0], 'start', { draft: v3 }, 'research', '3');
    await call(ids[0], 'prepare', { draft: v3, revision: 0, presentations, context_used: true }, 'research', '3');
    const revisedPresentations = [presentations[0], { ...presentations[1], docent_text: '수정 설명' }];
    const rerating = { ...v3, ratings: { A: v3Scores, B: {} } };
    await call(ids[0], 'prepare', { draft: rerating, revision: 1, presentations: revisedPresentations, context_used: true }, 'research', '3');
    const snapshot = (await db.query("select * from survey_export_wide where survey_version='3'")).rows[0];
    assert.equal(snapshot.personalized_docent_text, '수정 설명');
    assert.equal(snapshot.personalized_pp1, null);
    assert.equal(snapshot.general_pp1, 1);
    await call(ids[0], 'finish', { draft: v3, revision: 2 }, 'research', '3');
    const row = (await db.query("select * from survey_export_wide where survey_version='3'")).rows[0];
    assert.deepEqual(['pp', 'pu', 'con', 'sat', 'int'].map(scale => Number(row['personalized_' + scale + '_mean'])), [3, 3, 4, 5, 6]);
    assert.ok(['art_interest', 'museum_visit_frequency', 'docent_experience', 'personalized_pu2', 'personalized_con3', 'personalized_sat3', 'personalized_int2'].every(key => row[key] === null));
    assert.equal((await db.query("select general_pu_mean from survey_export_wide where survey_version='1' and status='completed'")).rows[0].general_pu_mean * 1, 5);
    await db.exec(await readFile(new URL('../supabase/005_survey_v4.sql', import.meta.url), 'utf8'));
    const v4 = { ...v3, step: 'final' };
    const v4Call = (action, payload) => call(ids[0], action, payload, 'research', '4');
    await v4Call('start', { draft: v4 });
    await v4Call('prepare', { draft: v4, revision: 0, presentations, context_used: false });
    assert.deepEqual(await v4Call('finish', { revision: 1, service_intent: 7 }), { conflict: true });
    const locked = await v4Call('reveal', { revision: 1, draft: { ...v4, step: 'intent' } });
    assert.ok(locked.evaluation_locked_at);
    assert.equal(locked.status, 'in_progress');
    for (const action of ['save', 'prepare', 'reveal']) {
      assert.deepEqual(await v4Call(action, { revision: 2, draft: v4 }), { conflict: true });
    }
    assert.deepEqual(await v4Call('finish', { revision: 2, service_intent: 8 }), { conflict: true });
    const v4Finished = await v4Call('finish', { revision: 2, service_intent: 7, draft: { ...v4, preferred: 'A' } });
    assert.equal(v4Finished.draft.preferred, 'B');
    const v4Wide = (await db.query("select * from survey_export_wide where survey_version='4'")).rows[0];
    assert.equal(v4Wide.status, 'completed');
    assert.equal(v4Wide.preferred_condition, 'personalized');
    assert.equal(v4Wide.preference_reason, '');
    assert.equal(v4Wide.personalized_service_intent, 7);
    assert.ok(v4Wide.evaluation_locked_at);
    assert.deepEqual(['pp', 'pu', 'con', 'sat'].map(scale => Number(v4Wide['personalized_' + scale + '_mean'])), [3, 3, 3, 4]);
    assert.ok(['con2', 'sat2', 'int1', 'int3', 'int_mean'].every(key => v4Wide['personalized_' + key] === null));
    const v4Long = (await db.query("select personalized_service_intent from survey_export_long where survey_version='4' order by presentation_order")).rows;
    assert.deepEqual(v4Long.map(entry => entry.personalized_service_intent), [null, 7]);
    const exportScript = await readFile(new URL('../supabase/export.psql', import.meta.url), 'utf8');
    const exportQueries = [...exportScript.matchAll(/^\\copy \((select .*)\) to /gm)].map(match => match[1]);
    assert.equal(exportQueries.length, 2);
    for (const query of exportQueries) {
      const { rows } = await db.query(query);
      assert.deepEqual(new Set(rows.map(entry => entry.survey_version)), new Set(['1', '2', '3', '4']));
      assert.ok(rows.some(entry => entry.survey_version === '4' && entry.personalized_service_intent === 7));
    }
    const prior = (await db.query("select * from survey_export_wide where survey_version='3'")).rows[0];
    assert.deepEqual(['pp', 'pu', 'con', 'sat', 'int'].map(scale => Number(prior['personalized_' + scale + '_mean'])), [3, 3, 4, 5, 6]);
    await db.exec(await readFile(new URL('../supabase/006_survey_v4_1.sql', import.meta.url), 'utf8'));
    await db.exec(await readFile(new URL('../supabase/007_docent_generation_metadata.sql', import.meta.url), 'utf8'));
    const v41Call = (action, payload) => call(ids[0], action, payload, 'research', '4.1');
    const v41 = await v41Call('start', { draft: v4 });
    assert.notEqual(v41.participant_id, v4Finished.participant_id);
    const v2Presentations = [presentations[0], { ...presentations[1], generation_method: 'fallback',
      docent_version: '2.0.0', generation_version: 'SURVEY_HYBRID_V2', generation_api_calls: 1,
      context_status: 'not_applied', fallback_reason: 'quota', fallback_used: true }];
    await v41Call('prepare', { draft: v4, revision: 0, presentations: v2Presentations, context_used: true });
    assert.ok((await v41Call('reveal', { draft: { ...v4, step: 'intent' }, revision: 1 })).evaluation_locked_at);
    assert.equal((await v41Call('finish', { revision: 2, service_intent: 6 })).status, 'completed');
    const paired = (await db.query("select * from survey_export_wide where survey_version in ('4', '4.1') order by survey_version")).rows;
    assert.deepEqual(paired.map(entry => entry.personalized_service_intent), [7, 6]);
    assert.ok(paired.every(entry => Number(entry.personalized_pu_mean) === 3));
    assert.deepEqual(paired.map(entry => entry.personalized_generation_api_calls), [null, 1]);
    assert.equal(paired[1].personalized_fallback_reason, 'quota');
    assert.equal(paired[1].personalized_context_status, 'not_applied');
    assert.equal(paired[1].personalized_generation_version, 'SURVEY_HYBRID_V2');
    await db.exec(await readFile(new URL('../supabase/008_survey_v5.sql', import.meta.url), 'utf8'));
    await db.exec(await readFile(new URL('../supabase/009_balanced_assignments.sql', import.meta.url), 'utf8'));
    await db.exec(await readFile(new URL('../supabase/010_context_v6.sql', import.meta.url), 'utf8'));
    for (const mode of ['pilot', 'research']) {
      const v5Call = (action, payload) => call(ids[0], action, payload, mode, '5');
      const started = await v5Call('start', { draft: v4 });
      assert.notEqual(started.participant_id, v41.participant_id);
      await assert.rejects(v5Call('prepare', { draft: v4, revision: 0, presentations, context_used: true }),
        /survey_v5_hosted_no_context/);
      await v5Call('prepare', { draft: v4, revision: 0, presentations, context_used: false });
      assert.ok((await v5Call('reveal', { draft: { ...v4, step: 'intent' }, revision: 1 })).evaluation_locked_at);
      const finished = await v5Call('finish', { revision: 2, service_intent: 6 });
      assert.equal(finished.status, 'completed');
      assert.equal((await v5Call('finish', { revision: 2, service_intent: 1 })).service_intent, 6);
    }
    for (const query of exportQueries) {
      const { rows } = await db.query(query);
      const v5Rows = rows.filter(row => row.survey_version === '5');
      assert.ok(v5Rows.length && v5Rows.every(row => row.study_mode === 'research' && !row.context_used));
      assert.ok(rows.some(row => row.survey_version === '4.1'));
    }
    const v6 = (action, payload) => call(ids[0], action, payload, 'research', '6');
    const v6Started = await v6('start', { draft: { ...v4, consent: false, step: 'consent' } });
    assert.ok(v6Started.group_id);
    const contextDraft = { ...v4, step: 'context' };
    const accepted = await v6('save', { revision: 0, draft: contextDraft });
    const token = '1c953d99-c48b-4547-817f-4cd4fc4970f2';
    const text = 'A fictional context, with original whitespace. ';
    const payload = { revision: accepted.revision, draft: v4, presentations: v2Presentations,
      context_used: true, context_text: text, prepare_token: token };
    assert.deepEqual(await v6('prepare', payload), { conflict: true });
    assert.deepEqual(await v6('claim_prepare', { revision: accepted.revision, token }), { claimed: true });
    assert.deepEqual(await v6('claim_prepare', { revision: accepted.revision, token }), { conflict: true });
    const prepared = await v6('prepare', payload);
    assert.equal(prepared.context_text, text);
    const v6Locked = await v6('reveal', { revision: prepared.revision, draft: { ...v4, step: 'intent' } });
    const v6Finished = await v6('finish', { revision: v6Locked.revision, service_intent: 5 });
    assert.equal(v6Finished.status, 'completed');
    for (const view of ['survey_export_long', 'survey_export_wide']) {
      const result = await db.query(`select context_text, context_entered from ${view} where survey_version='6'`);
      assert.ok(result.rows.length && result.rows.every(row => row.context_entered && row.context_text === text));
    }
    await db.exec(await readFile(new URL('../supabase/011_atomic_submission.sql', import.meta.url), 'utf8'));
    const attemptId = 'aba1c04d-19ec-4b05-a578-45b26bc5f062';
    const reopenedId = 'aa17e3f5-d34c-4f03-a9dd-bef5f795155c';
    const attempt = async (action, payload = {}, id = reopenedId) => (await db.query(
      "select public.survey_attempt($1,'6','pilot',$2,$3) as response", [ids[1], action, { ...payload, attempt_id: id }],
    )).rows[0].response;
    const initial = await attempt('open', { draft: { step: 'consent', consent: false } }, attemptId);
    const reopened = await attempt('open', { draft: { step: 'consent', consent: false } });
    assert.equal(reopened.group_id, initial.group_id);
    assert.deepEqual(await attempt('get', {}, attemptId), { conflict: true });
    await attempt('claim', { revision: reopened.revision, token });
    const staged = await attempt('prepared', { revision: reopened.revision, token,
      snapshot: { presentations: v2Presentations, fingerprint: 'test', context_used: true } });
    assert.equal(staged.context_text, null);
    assert.equal(staged.consent_given, false);
    const counts = async () => (await db.query(
      `select (select count(*)::int from evaluations where participant_id=$1) as evaluations,
       (select count(*)::int from final_comparisons where participant_id=$1) as comparisons`, [staged.participant_id],
    )).rows[0];
    const final = { revision: staged.revision, draft: v4, fingerprint: 'test', context_text: text, service_intent: 5 };
    await assert.rejects(attempt('submit', { ...final, service_intent: 9 }), /could not complete/);
    assert.deepEqual(await counts(), { evaluations: 0, comparisons: 0 });
    assert.equal((await attempt('get')).status, 'in_progress');
    const committed = await attempt('submit', final);
    assert.equal(committed.status, 'completed');
    assert.equal(committed.context_text, text);
    assert.equal(committed.service_intent, 5);
    assert.deepEqual(await counts(), { evaluations: 2, comparisons: 1 });
    assert.deepEqual(await attempt('submit', { ...final, service_intent: 1 }), committed);
    await db.exec(await readFile(new URL('../supabase/012_survey_v7.sql', import.meta.url), 'utf8'));
    await db.exec(await readFile(new URL('../supabase/013_preview_attempt_recovery.sql', import.meta.url), 'utf8'));

    const newScores = { PP1: 2, PP2: 4, PP3: 6, PU1: 5, CON1: 3, SAT1: 7 };
    const newDraft = {
      ...v4, consent: true, consent_version: 'dev-3', step: 'intent',
      ratings: { A: newScores, B: newScores }, preferred: 'similar', reason: '',
    };
    const versionedAttempt = (version, mode, owner, id) => async (action, payload = {}) => (await db.query(
      'select public.survey_attempt($1,$2,$3,$4,$5) as response',
      [owner, version, mode, action, { ...payload, attempt_id: id }],
    )).rows[0].response;
    for (const [version, mode, owner, id, contextUsed] of [
      ['7', 'pilot', ids[0], '6f80b4b1-96f8-43df-86aa-8d5441120007', false],
      ['8', 'research', ids[1], '6f80b4b1-96f8-43df-86aa-8d5441120008', true],
    ]) {
      const currentAttempt = versionedAttempt(version, mode, owner, id);
      const opened = await currentAttempt('open', { draft: { step: 'consent', consent: false } });
      assert.ok(opened.group_id);
      const prepareToken = '550e8400-e29b-41d4-a716-446655440000';
      await currentAttempt('claim', { revision: opened.revision, token: prepareToken });
      const preparedAttempt = await currentAttempt('prepared', {
        revision: opened.revision, token: prepareToken,
        snapshot: {
          presentations: v2Presentations, fingerprint: `v${version}`,
          profile_fingerprint: `profile-v${version}`, context_used: contextUsed,
        },
      });
      const currentPublicPresentations = v2Presentations.map(({ explanation_label, artwork_id, docent_text }) =>
        ({ explanation_label, artwork_id, docent_text }));
      const otherTabId = `7f80b4b1-96f8-43df-86aa-8d544112000${version === '8' ? '9' : '8'}`;
      const otherTabAttempt = versionedAttempt(version, mode, owner, otherTabId);
      await otherTabAttempt('open', { draft: { step: 'consent', consent: false } });
      assert.deepEqual(await currentAttempt('get', {
        revision: preparedAttempt.revision,
        preview_fingerprint: `v${version}`, preview_profile_fingerprint: `profile-v${version}`,
        preview_presentations: currentPublicPresentations.map((item, index) =>
          index === 0 ? { ...item, docent_text: 'different docent' } : item),
      }), { conflict: true });
      assert.equal((await otherTabAttempt('get')).attempt_id, otherTabId);
      const recovered = await currentAttempt('get', {
        revision: preparedAttempt.revision,
        preview_fingerprint: `v${version}`, preview_profile_fingerprint: `profile-v${version}`,
        preview_presentations: currentPublicPresentations,
      });
      assert.equal(recovered.attempt_id, id);
      assert.equal(recovered.revision, preparedAttempt.revision);
      const submitted = await currentAttempt('submit', {
        revision: preparedAttempt.revision,
        draft: { ...newDraft, consent_version: version === '8' ? 'dev-4' : 'dev-3' },
        fingerprint: `v${version}`,
        context_text: contextUsed ? text : null,
        service_intent: 5,
      });
      assert.equal(submitted.status, 'completed');
      assert.equal(submitted.context_text, contextUsed ? text : null);
      const exported = (await db.query(
        'select survey_version, pu1, pu3, pu_mean from survey_export_long where participant_id=$1',
        [submitted.participant_id],
      )).rows;
      assert.equal(exported.length, 2);
      assert.ok(exported.every(row => row.survey_version === version && Number(row.pu1) === 5
        && row.pu3 === null && Number(row.pu_mean) === 5));
      const countsForAttempt = (await db.query(
        'select count(*)::int as evaluations from evaluations where participant_id=$1',
        [submitted.participant_id],
      )).rows[0];
      assert.equal(countsForAttempt.evaluations, 2);
      assert.deepEqual(await currentAttempt('submit', {
        revision: preparedAttempt.revision, draft: newDraft, fingerprint: `v${version}`, service_intent: 5,
      }), submitted);
    }
    const historical = (await db.query(
      "select pu1, pu3, pu_mean from survey_export_long where survey_version='6' and participant_id=$1",
      [v6Started.participant_id],
    )).rows;
    assert.ok(historical.length && historical.every(row =>
      Number(row.pu1) === 2 && Number(row.pu3) === 4 && Number(row.pu_mean) === 3));
    await db.exec('set role authenticated');
    for (const table of ['participants', 'evaluations', 'final_comparisons', 'experiment_assignments', 'survey_export_long']) {
      await assert.rejects(db.query(`select * from ${table}`), /permission denied/);
    }
    await assert.rejects(call(ids[1], 'get'), /permission denied/);
    await assert.rejects(attempt('get'), /permission denied/);
  } finally {
    await db.close();
  }
});

test('Version 5 allocation balances live load and completed responses within each study mode', async () => {
  const db = await PGlite.create();
  try {
    await db.exec('create role anon; create role authenticated; create role service_role; create schema auth; create table auth.users(id uuid primary key);');
    const migrations = [
      '001_survey.sql', '002_exports.sql', '003_optional_preference_reason.sql',
      '004_survey_v3.sql', '005_survey_v4.sql', '006_survey_v4_1.sql',
      '007_docent_generation_metadata.sql', '008_survey_v5.sql', '009_balanced_assignments.sql',
    ];
    const apply = async file => db.exec(await readFile(new URL(`../supabase/${file}`, import.meta.url), 'utf8'));
    for (const file of migrations.slice(0, -1)) await apply(file);
    const owners = async count => (await db.query(
      'insert into auth.users select gen_random_uuid() from generate_series(1,$1::int) returning id', [count],
    )).rows.map(row => row.id);
    const [legacyOwner] = await owners(1);
    const draft = { step: 'consent', consent: false };
    const call = async (owner, action, payload, mode = 'pilot') => (await db.query(
      "select public.survey_session($1, '5', $2, $3, $4) as response", [owner, mode, action, payload],
    )).rows[0].response;
    const start = (owner, mode) => call(owner, 'start', { draft }, mode);
    const legacy = await start(legacyOwner);
    await db.query(
      "update participants set started_at = now() - interval '2 hours', group_id = 3 where participant_id = $1",
      [legacy.participant_id],
    );
    await apply(migrations.at(-1));

    const seed = async (group, status, count, version = '5') => {
      for (const id of await owners(count)) {
        await db.query(
          `insert into participants(anonymous_auth_id,survey_version,study_mode,group_id,status,draft)
           values ($1,$2,'pilot',$3,$4,$5)`, [id, version, group, status, draft],
        );
      }
    };
    await seed(1, 'completed', 3);
    await seed(2, 'in_progress', 3);
    await seed(3, 'completed', 1);
    await seed(4, 'completed', 2);
    await seed(3, 'completed', 4, '4.1');
    const inspection = await readFile(new URL('../supabase/group_status.sql', import.meta.url), 'utf8');
    const report = (await db.query(inspection)).rows;
    assert.equal(report.length, 8);
    assert.deepEqual(report.filter(row => row.study_mode === 'research').map(row => Number(row.assigned_participants)), [0, 0, 0, 0]);
    const third = report.find(row => row.study_mode === 'pilot' && row.experiment_group === 'G3');
    assert.equal(Number(third.assigned_participants), 2);
    assert.equal(Number(third.completed_participants), 1);
    assert.equal(Number(third.inactive_participants), 1);
    assert.equal(Number(third.completion_rate_pct), 50);
    const second = report.find(row => row.study_mode === 'pilot' && row.experiment_group === 'G2');
    assert.equal(Number(second.active_participants), 3);
    const [first, next, thirdNew] = await owners(3);
    assert.deepEqual([(await start(first)).group_id, (await start(next)).group_id, (await start(thirdNew)).group_id], [3, 3, 4]);
    // Trust the existing group even when an old session becomes active again.
    const resumed = await start(legacyOwner);
    assert.equal(resumed.participant_id, legacy.participant_id);
    assert.equal(resumed.group_id, 3);
    assert.equal(resumed.revision, legacy.revision);
    assert.ok(resumed.last_activity_at);
    await db.query("update participants set last_activity_at = now() - interval '2 hours' where participant_id = $1", [legacy.participant_id]);
    const saved = await call(legacyOwner, 'save', { draft, revision: resumed.revision });
    assert.ok(Date.parse(saved.last_activity_at) > Date.now() - 60_000);
    // Submit simultaneous client calls, including a repeated owner, to an independent research scope.
    const researchOwners = [legacyOwner, ...await owners(7)];
    const results = await Promise.all([...researchOwners, legacyOwner, legacyOwner].map(owner => start(owner, 'research')));
    const distinct = results.slice(0, 8);
    for (const group of [1, 2, 3, 4]) assert.equal(distinct.filter(row => row.group_id === group).length, 2);
    assert.equal(new Set(results.map(row => row.participant_id)).size, 8);
    assert.ok(results.slice(8).every(row => row.participant_id === results[0].participant_id && row.group_id === results[0].group_id));
    assert.notEqual(results[0].participant_id, legacy.participant_id);
    await db.exec('set role service_role');
    assert.equal((await start(legacyOwner)).group_id, 3);
    await db.exec('set role authenticated');
    await assert.rejects(db.query(inspection), /permission denied/);
    await assert.rejects(start(legacyOwner), /permission denied/);
  } finally {
    await db.close();
  }
});
