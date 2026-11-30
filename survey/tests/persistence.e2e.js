import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { parseEnv } from 'node:util';
import { chromium } from 'playwright-core';

const mode = process.env.SURVEY_TEST_MODE || 'development';
const version = process.env.SURVEY_TEST_VERSION || '7';
const variant = process.env.SURVEY_TEST_CONTEXT || 'skip';
const contexts = {
  skip: null,
  generated: '색의 대비를 보고 싶어요.',
  blocked: '가상의 테스트 이메일 nobody@example.invalid. 색의 대비를 보고 싶어요.',
};
assert.ok(Object.hasOwn(contexts, variant));
const syntheticContext = contexts[variant];
assert.ok(['development', 'pilot'].includes(mode));
const url = process.env.SURVEY_TEST_URL || 'http://127.0.0.1:5173';
const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH || (process.platform === 'win32'
    ? 'C:/Program Files/Google/Chrome/Application/chrome.exe' : undefined),
});
const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
page.setDefaultTimeout(15000);
const button = name => page.getByRole('button', { name, exact: true });
const heading = name => page.getByRole('heading', { name });
const next = () => button('다음').click();
const calls = [];
let failures = 3;

async function start() {
  await button('설문 시작하기').click();
  await heading('연구 참여 안내').waitFor();
  assert.equal(await page.getByRole('checkbox').isChecked(), false);
  assert.equal(await button('동의하고 계속하기').isDisabled(), true);
}
async function reloadHome() {
  const before = calls.length;
  await page.reload();
  await button('설문 시작하기').waitFor();
  assert.equal(calls.length, before);
}
async function agree() {
  const before = calls.length;
  await page.locator('.content[aria-busy="false"]').waitFor();
  await page.locator('.agreement').click();
  await button('동의하고 계속하기').click();
  await heading(/어떤 경험을 하고 싶나요/).waitFor();
  assert.equal(calls.length, before);
}

try {
  await page.route('**/api/survey', async route => {
    const body = route.request().postDataJSON();
    calls.push({ action: body.action, owner: body.session, attempt: body.attemptId });
    if (body.action === 'submit_attempt' && failures) {
      failures--;
      if (failures === 2) return route.abort();
      return route.fulfill({ status: 503, json: { error: '테스트 저장 오류' } });
    }
    return route.continue();
  });
  await page.goto(url);
  await start();
  await reloadHome();
  await start();
  await agree();
  await page.locator('.choice').first().click();
  await next();
  await heading(/어떤 이야기가/).waitFor();
  await reloadHome();
  await start();
  const opens = calls.filter(call => call.action === 'open_attempt');
  assert.equal(new Set(opens.map(call => call.owner)).size, 1);
  assert.equal(new Set(opens.map(call => call.attempt)).size, 3);
  const owner = opens[0].owner;
  await agree();
  for (const title of [/어떤 경험을 하고 싶나요/, /어떤 이야기가/, /어느 정도 깊이/]) {
    await heading(title).waitFor();
    await page.locator('.choice').first().click();
    await next();
  }
  if (version === '8') {
    await heading(/기분이나 이야기가 있나요/).waitFor();
    if (syntheticContext === null) {
      await button('건너뛰기').click();
    } else {
      await page.locator('textarea').fill(syntheticContext);
      await next();
    }
  }
  await heading('작품 감상을 준비하고 있어요.').waitFor();
  for (const label of ['A', 'B']) {
    await page.locator('.viewing .artwork').waitFor();
    await next();
    await heading('설명 ' + label + ' 평가').waitFor();
    for (const scale of await page.locator('.scale').all()) await scale.locator('label').nth(4).click();
    await next();
  }
  await heading('최종 비교 평가').waitFor();
  await page.getByText('두 설명이 비슷했다', { exact: true }).click();
  await page.locator('textarea').fill('Synthetic atomic submission verification');
  await next();
  await heading('서비스 이용의도').waitFor();
  await page.locator('.scale label').nth(4).click();
  await button('설문 제출').dblclick();
  await page.getByRole('alert').waitFor();
  assert.equal(await page.locator('.finished').count(), 0);
  assert.equal(await page.locator('.scale .marked').count(), 1);
  await button('설문 제출').dblclick();
  await heading('참여해 주셔서 감사합니다.').waitFor();
  assert.equal(calls.filter(call => call.action === 'submit_attempt').length, 4);
  assert.ok(calls.every(call => ['open_attempt', 'prepare_attempt', 'preview_attempt', 'submit_attempt'].includes(call.action)));
  assert.equal(await page.evaluate(() => Object.keys(localStorage).some(k => k.startsWith('muze-survey-draft:'))), false);

  if (mode === 'pilot') {
    const e = parseEnv(await readFile(new URL('../.env', import.meta.url), 'utf8'));
    const read = async (table, query) => {
      const response = await fetch(e.SURVEY_SUPABASE_URL + '/rest/v1/' + table + '?' + query, {
        headers: { apikey: e.SURVEY_SUPABASE_SERVICE_ROLE_KEY },
        signal: AbortSignal.timeout(12000),
      });
      assert.equal(response.status, 200);
      return response.json();
    };
    const participants = await read('participants',
      'select=participant_id,status,consent_given,consent_version,service_intent,group_id,context_text,presentations'
        + '&study_mode=eq.pilot&survey_version=eq.' + version + '&anonymous_auth_id=eq.' + owner);
    assert.equal(participants.length, 1);
    const participant = participants[0];
    assert.equal(participant.status, 'completed');
    assert.equal(participant.consent_given, true);
    assert.equal(participant.consent_version, version === '8' ? 'dev-4' : 'dev-3');
    assert.equal(participant.service_intent, 5);
    assert.ok([1, 2, 3, 4].includes(participant.group_id));
    assert.equal(participant.context_text, syntheticContext);
    if (version === '8') {
      const personal = participant.presentations.find(item => item.condition === 'personalized');
      if (variant === 'generated') {
        assert.equal(personal.generation_api_calls, 1);
        assert.equal(personal.generation_status, 'generated');
        assert.equal(personal.fallback_used, false);
        assert.ok(personal.context_generalized && personal.context_generalized !== syntheticContext);
        console.log('Gemini success:', personal.context_status);
      } else {
        assert.equal(personal.generation_api_calls, 0);
        assert.equal(personal.docent_version, '2.0.0');
        assert.equal(personal.fallback_reason, variant === 'blocked' ? 'context_not_generalized' : null);
      }
      const exported = await read('survey_export_long', 'select=context_text,generation_api_calls,fallback_reason&condition=eq.personalized&participant_id=eq.' + participant.participant_id);
      assert.equal(exported.length, 1);
      assert.equal(exported[0].context_text, syntheticContext);
      assert.equal(exported[0].generation_api_calls, variant === 'generated' ? 1 : 0);
    }
    const filter = '&participant_id=eq.' + participant.participant_id;
    assert.equal((await read('evaluations', 'select=participant_id' + filter)).length, 2);
    assert.deepEqual(await read('final_comparisons', 'select=preference_reason' + filter),
      [{ preference_reason: 'Synthetic atomic submission verification' }]);
    console.log('Supabase pilot: one completed participant, two evaluations and one final comparison.');
  }
  await reloadHome();
  await start();
  await page.locator('.content[aria-busy="false"]').waitFor();
  assert.notEqual(calls.at(-1).owner, owner);
  console.log('Mobile: fresh starts, same assignment identity for incomplete attempts, retries and one completed submission verified.');
} finally {
  await browser.close();
}
