import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { parseEnv } from 'node:util';
import { setTimeout as delay } from 'node:timers/promises';
import { chromium } from 'playwright-core';

const mode = process.env.SURVEY_TEST_MODE || 'development';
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
const choose = index => page.locator('.choice').nth(index).click();
const surveyResponse = (action, status) => page.waitForResponse(response =>
  new URL(response.url()).pathname === '/api/survey' &&
  response.request().postDataJSON()?.action === action && response.status() === status);

let owner;
let duration;
let firstSaveCompleted = false;
let firstSaveRevision;
let lostResponse = false;
let failFinish = true;
let latestRevision = -1;
let activeWrites = 0;
let finishAttempts = 0;
let starts = 0;
let anonymousSignups = 0;
const conflicts = [];
const savesCompleted = [];
const saveTimes = [];
let releaseLost;
const holdLost = new Promise(resolve => { releaseLost = resolve; });
try {
  page.on('request', req => {
    const path = new URL(req.url()).pathname;
    if (path === '/api/survey' && req.postDataJSON()?.action === 'start') starts++;
    if (path === '/auth/v1/signup') anonymousSignups++;
  });
  const reloadHome = async () => {
    const before = [starts, anonymousSignups];
    await page.reload();
    await button('설문 시작하기').waitFor();
    assert.deepEqual([starts, anonymousSignups], before);
    assert.equal(await page.locator('.finished, .viewing, .agreement').count(), 0);
  };
  const resume = async () => {
    const started = surveyResponse('start', 200);
    await button('설문 시작하기').click();
    const result = await started;
    assert.equal(result.request().postDataJSON().session, owner);
    return result.json();
  };
  await page.route('**/api/survey', async route => {
    const body = route.request().postDataJSON();
    if (body.action === 'finish') {
      finishAttempts++;
      if (failFinish) {
        failFinish = false;
        return route.fulfill({ status: 503, json: { error: '테스트 제출 실패' } });
      }
    }
    if (body.action !== 'save') return route.continue();
    activeWrites++;
    if (activeWrites > 1 && !lostResponse) conflicts.push('overlapping writes');
    try {
      if (firstSaveRevision === undefined) {
        firstSaveRevision = body.revision;
        await delay(800);
        firstSaveCompleted = true;
        return route.fulfill({ status: 503, json: { error: '테스트 네트워크 지연' } });
      }
      const sent = performance.now();
      const response = await route.fetch();
      saveTimes.push(performance.now() - sent);
      if (response.status() === 200) {
        const data = await response.json();
        if (data.revision < latestRevision) conflicts.push('revision went backwards');
        latestRevision = data.revision;
        savesCompleted.push(body.draft.step);
      }
      if (body.draft.step === 'rateA' && !lostResponse) {
        lostResponse = true;
        await holdLost;
        return route.abort().catch(() => {});
      }
      return route.fulfill({ response });
    } finally {
      activeWrites--;
    }
  });
  await page.goto(url);
  const started = surveyResponse('start', 200);
  await button('설문 시작하기').click();
  const startResponse = await started;
  owner = startResponse.request().postDataJSON().session;
  assert.equal((await startResponse.json()).mode, mode);
  const agreement = page.getByRole('checkbox');
  await heading('연구 참여 안내').waitFor();
  assert.equal(await agreement.isChecked(), false);
  assert.equal(await button('동의하고 계속하기').isDisabled(), true);
  await page.locator('.agreement').click();
  await reloadHome();
  assert.equal((await resume()).draft.consent, false);
  await agreement.waitFor();
  assert.equal(await agreement.isChecked(), false);
  assert.equal(await button('동의하고 계속하기').isDisabled(), true);
  await page.locator('.agreement').click();
  const consentResponse = surveyResponse('consent', 200);
  await button('동의하고 계속하기').click();
  const consentDraft = (await (await consentResponse).json()).draft;
  assert.equal(consentDraft.consent_version, 'dev-2');
  assert.ok(Number.isFinite(Date.parse(consentDraft.consent_at)));
  await heading(/어떤 경험을 하고 싶나요/).waitFor();
  await choose(0);
  const clock = performance.now();
  await next();
  await heading(/어떤 이야기가/).waitFor();
  duration = performance.now() - clock;
  assert.ok(!firstSaveCompleted, 'the next screen must render before the delayed response');
  await choose(0);
  await button('이전 화면').click();
  await heading(/어떤 경험을 하고 싶나요/).waitFor();
  await choose(1);
  await next();
  await heading(/어떤 이야기가/).waitFor();
  assert.equal(await page.locator('.choice.chosen').count(), 1);
  await next();
  await heading(/어느 정도 깊이/).waitFor();
  await choose(0);
  const preparationStarted = performance.now();
  await next();
  await heading('작품 감상을 준비하고 있어요.').waitFor();
  assert.equal(await page.getByText('잠시만 기다려 주세요.').count(), 1);
  await page.locator('.preparation-dots img').evaluateAll(images => Promise.all(images.map(img => img.decode())));
  await page.locator('.preparation .back img').evaluate(img => img.decode());
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  const dots = await page.locator('.preparation-dots').boundingBox();
  assert.equal(dots.width, 47);
  assert.equal(dots.height, 9);
  if (process.env.SURVEY_UX_CAPTURE) {
    await page.setViewportSize({ width: 402, height: 874 });
    await page.screenshot({ path: process.env.SURVEY_UX_CAPTURE, animations: 'disabled' });
    await page.setViewportSize({ width: 390, height: 844 });
  }
  await page.locator('.viewing .artwork').waitFor();
  const preparationDuration = performance.now() - preparationStarted;
  assert.ok(preparationDuration >= 1500);
  await reloadHome();
  await resume();
  await page.locator('.viewing .artwork').waitFor();
  assert.equal(await page.locator('.preparation').count(), 0);
  await button('다음').dblclick();
  await heading('설명 A 평가').waitFor();
  const scale = index => page.locator('.scale').nth(index).locator('label').nth(4);
  await scale(0).click();
  await page.waitForFunction(() => JSON.parse(localStorage.getItem(
    Object.keys(localStorage).find(key => key.startsWith('muze-survey-draft:')),
  )).draft.ratings.A.PP1 === 5);
  for (let i = 0; i < 400 && !lostResponse; i++) await delay(25);
  assert.ok(lostResponse, 'the server must commit before reload');
  const resumed = surveyResponse('save', 200);
  await reloadHome();
  releaseLost();
  await resume();
  await heading('설명 A 평가').waitFor();
  assert.equal(await page.locator('.scale .marked').count(), 1);
  await resumed;
  for (const label of ['A', 'B']) {
    await heading('설명 ' + label + ' 평가').waitFor();
    for (let i = label === 'A' ? 1 : 0; i < 7; i++) await scale(i).click();
    await next();
    if (label === 'A') {
      await page.locator('.viewing .artwork').waitFor();
      await next();
    }
  }
  await heading('최종 비교 평가').waitFor();
  await page.getByText('두 설명이 비슷했다', { exact: true }).click();
  await page.locator('textarea').fill('Pilot UX transition and save queue verification');
  const revealed = surveyResponse('reveal', 200);
  await next();
  assert.equal((await (await revealed).json()).draft.profile.why, 'RELAXATION');
  await heading('서비스 이용의도').waitFor();
  await scale(0).click();
  await button('설문 제출').click();
  await page.getByRole('alert').getByText(mode === 'pilot'
    ? '설문 제출을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.' : '테스트 제출 실패').waitFor();
  assert.equal(await page.locator('.finished').count(), 0);
  const finished = surveyResponse('finish', 200);
  await button('설문 제출').dblclick();
  assert.equal((await (await finished).json()).completed, true);
  await heading('참여해 주셔서 감사합니다.').waitFor();
  await reloadHome();
  const completed = await resume();
  assert.equal(completed.completed, true);
  assert.equal(completed.draft.consent_at, consentDraft.consent_at);
  await heading('연구 참여 안내').waitFor();
  assert.equal(await page.locator('.finished').count(), 0);
  assert.equal(await page.getByRole('checkbox').isChecked(), false);
  assert.equal(await button('동의하고 계속하기').isDisabled(), true);
  const newOwner = await page.evaluate(() => Object.keys(localStorage)
    .find(key => key.startsWith('muze-survey-draft:'))?.split(':').at(-1));
  assert.ok(newOwner);
  assert.notEqual(newOwner, owner);
  assert.equal(anonymousSignups, mode === 'pilot' ? 2 : 0);
  assert.equal(finishAttempts, 2);
  assert.ok(savesCompleted.filter(step => step === 'rateA').length >= 2);
  assert.deepEqual(conflicts, []);
  console.log(JSON.stringify({ mode, optimisticMs: Math.round(duration), simulatedNetworkDelayMs: 800,
    preparationMs: Math.round(preparationDuration), finishAttempts,
    typicalSaveRoundTripMs: Math.round(saveTimes.sort((a, b) => a - b)[Math.floor(saveTimes.length / 2)]) }));

  if (mode === 'pilot') {
    const env = parseEnv(await readFile(new URL('../.env', import.meta.url), 'utf8'));
    const read = async (table, query) => {
      const response = await fetch(env.SURVEY_SUPABASE_URL + '/rest/v1/' + table + '?' + query, {
        headers: { apikey: env.SURVEY_SUPABASE_SERVICE_ROLE_KEY },
        signal: AbortSignal.timeout(12000),
      });
      assert.equal(response.status, 200, table);
      return response.json();
    };
    const participants = await read('participants',
      'select=participant_id,status,service_intent,group_id,consent_given,consent_version,draft&anonymous_auth_id=eq.' + owner +
      '&study_mode=eq.pilot&survey_version=eq.5');
    assert.equal(participants.length, 1);
    const participant = participants[0];
    assert.equal(participant.status, 'completed');
    assert.equal(participant.service_intent, 5);
    assert.equal(participant.consent_given, true);
    assert.equal(participant.consent_version, consentDraft.consent_version);
    assert.equal(participant.draft.consent_at, consentDraft.consent_at);
    assert.ok([1, 2, 3, 4].includes(participant.group_id));
    const filter = '&participant_id=eq.' + participant.participant_id;
    const evaluations = await read('evaluations', 'select=condition,docent_version,submitted_at,pp1' + filter);
    assert.equal(evaluations.length, 2);
    assert.ok(evaluations.every(row => row.submitted_at && row.pp1 === 5));
    assert.equal(evaluations.find(row => row.condition === 'personalized').docent_version, '2.0.0');
    const comparisons = await read('final_comparisons', 'select=preferred_explanation,preference_reason' + filter);
    assert.deepEqual(comparisons, [{ preferred_explanation: 'similar',
      preference_reason: 'Pilot UX transition and save queue verification' }]);
    console.log('Supabase pilot: one completed participant, two evaluations, and one final comparison.');
  }
} finally {
  releaseLost();
  await browser.close();
}
