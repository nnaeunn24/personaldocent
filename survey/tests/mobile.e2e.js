import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { chromium } from 'playwright-core';

const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH || (process.platform === 'win32'
    ? 'C:/Program Files/Google/Chrome/Application/chrome.exe' : undefined),
  headless: true,
});
const directory = process.env.SURVEY_TEST_SCREENSHOTS || '.local/screens';
await mkdir(directory, { recursive: true });
const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
page.setDefaultTimeout(8000);
const url = process.env.SURVEY_TEST_URL || 'http://127.0.0.1:5173';
const contextVersion = process.env.SURVEY_TEST_CONSENT_VERSION === 'research-v2';
const errors = [];
page.on('pageerror', error => errors.push(error.message));
const text = value => page.getByText(value, { exact: true });
const heading = value => page.getByRole('heading', { name: value });
const button = value => page.getByRole('button', { name: value, exact: true });
const forward = () => button('다음').click();
const choose = async () => page.locator('.choice').first().click();
async function reloadAndStart() {
  await page.reload();
  await button('설문 시작하기').waitFor();
  await button('설문 시작하기').click();
}
async function checkScaleWidths() {
  for (const width of [360, 375, 390, 430]) {
    await page.setViewportSize({ width, height: 844 });
    await fit();
    const measurements = await page.locator('.scale').evaluateAll(scales => scales.map(scale => {
      const buttons = [...scale.querySelectorAll('label')].map(el => el.getBoundingClientRect());
      const label = scale.nextElementSibling.children[1].getBoundingClientRect();
      const center = bounds => (bounds.left + bounds.right) / 2;
      return {
        widths: buttons.map(b => b.width),
        gaps: buttons.slice(1).map((b, i) => b.left - buttons[i].right),
        delta: Math.abs(center(buttons[3]) - center(label)),
        pageDelta: Math.abs(center(label) - innerWidth / 2),
      };
    }));
    assert.ok(measurements.length > 0);
    for (const { widths, gaps, delta, pageDelta } of measurements) {
      assert.ok(Math.max(...widths) - Math.min(...widths) < .1);
      assert.ok(Math.max(...gaps) - Math.min(...gaps) < .1);
      assert.ok(delta < .1 && pageDelta < .1);
    }
  }
  await page.setViewportSize({ width: 390, height: 844 });
}
async function checkChoiceWidths() {
  for (const width of [360, 375, 390, 430]) {
    await page.setViewportSize({ width, height: 844 });
    await fit();
    const spacing = await page.locator('.choices').evaluate(group => ({
      gap: getComputedStyle(group).rowGap,
      paddings: [...group.querySelectorAll('.choice')].map(choice => getComputedStyle(choice).padding),
    }));
    assert.equal(spacing.gap, '10px');
    assert.ok(spacing.paddings.every(padding => padding === '10px 16px'));
    assert.ok(await page.locator('.choice').evaluateAll(choices => choices.every(choice => {
      const bounds = choice.getBoundingClientRect();
      const label = choice.querySelector('span');
      const icon = choice.querySelector('img');
      return bounds.left >= 0 && bounds.right <= innerWidth
        && label.scrollWidth <= label.clientWidth + 1
        && icon.getBoundingClientRect().left >= label.getBoundingClientRect().right;
    })));
  }
  await page.setViewportSize({ width: 390, height: 844 });
}
async function checkHeader() {
  await button('이전 화면').waitFor();
  assert.equal(Math.round((await page.locator('.top').boundingBox()).height), 60);
  assert.deepEqual(await page.locator('.back').boundingBox().then(({ width, height }) => [width, height]), [44, 44]);
  assert.equal(await text('müze. 사용자 평가 설문').count(), 0);
  assert.equal(await page.locator('progress, [role=progressbar]').count(), 0);
  assert.equal(await page.getByText(/설문 진행률|문항 응답|개인화 질문 진행률/).count(), 0);
}
const fit = async () => {
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  assert.equal(await page.locator('img').evaluateAll(images => images.every(image => image.complete && image.naturalWidth > 0)), true);
};
async function checkPosterCover(target) {
  assert.ok(await target.locator('.posters').evaluate(posters => {
    const image = posters.querySelector('.poster-slide.active img').getBoundingClientRect();
    const pocket = posters.querySelector('.pocket').getBoundingClientRect();
    return pocket.top < image.bottom && pocket.bottom >= image.bottom - 1;
  }));
}
const rate = async (letter) => {
  await heading('설명 ' + letter + ' 평가').waitFor();
  assert.equal(await page.evaluate(() => scrollY), 0);
  assert.equal(await page.locator('.screen-title').evaluate(el => getComputedStyle(el).fontSize), '14px');
  assert.equal(await page.locator('.screen-title').evaluate(el => getComputedStyle(el).fontWeight), '400');
  assert.equal(await page.locator('.question').count(), 6);
  await heading('이 도슨트 설명은 작품을 이해하고 감상하는 데 도움이 되었다.').waitFor();
  assert.equal(await page.locator('.question-title').first().evaluate(el => getComputedStyle(el).fontSize), '18px');
  assert.equal(await page.locator('.question-title').first().evaluate(el => getComputedStyle(el).fontWeight), '600');
  assert.equal(await page.locator('.scale label').first().evaluate(el => getComputedStyle(el).fontWeight), '400');
  const questionGaps = await page.locator('.content').evaluate(content => {
    const questions = [...content.querySelectorAll(':scope > .question')];
    return questions.slice(0, -1).map((question, index) => {
      const bounds = selector => question.querySelector(selector).getBoundingClientRect();
      const title = bounds('.question-title');
      const scale = bounds('.scale');
      const legend = bounds('.legend');
      const nextTitle = questions[index + 1].querySelector('.question-title').getBoundingClientRect();
      return { titleToNumbers: scale.top - title.bottom, labelsToNextQuestion: nextTitle.top - legend.bottom };
    });
  });
  assert.ok(questionGaps.every(({ titleToNumbers, labelsToNextQuestion }) => labelsToNextQuestion > titleToNumbers));
  assert.equal(await button('다음').isDisabled(), true);
  await checkHeader();
  await checkScaleWidths();
  await page.locator('summary').click();
  await page.locator('details .artwork').evaluate(image => image.decode());
  await page.locator('summary').click();
  for (const question of await page.locator('.question').all()) {
    await question.locator('.scale label').nth(5).click();
  }
  assert.ok(await page.evaluate(() => scrollY > 0));
  assert.equal(await page.locator('.scale .marked').count(), 6);
  await forward();
};
try {
  await page.goto(url, { waitUntil: 'networkidle' });
  await fit();
  for (const [width, height] of [[360, 640], [375, 667], [390, 844], [393, 852], [412, 915], [430, 932]]) {
    await page.setViewportSize({ width, height });
    await page.evaluate(() => document.fonts.ready);
    await fit();
    await checkPosterCover(page);
    assert.ok(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight + 1), `${width} × ${height}`);
    const start = await button('설문 시작하기').boundingBox();
    assert.ok(start.y + start.height <= height, `${width} × ${height} start button`);
  }
  await page.setViewportSize({ width: 390, height: 844 });
  const timingPage = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true });
  let openCompleted = false;
  const initialization = Promise.withResolvers();
  await timingPage.route('**/api/survey', async route => {
    await initialization.promise;
    openCompleted = true;
    await route.fulfill({ json: {
      draft: { step: 'consent', consent: false, profile: {}, ratings: { A: {}, B: {} },
        timings: { A: {}, B: {} }, preferred: '', reason: '' },
      presentations: [], revision: 0, completed: false, mode: 'development',
      surveyVersion: '8', consentVersion: process.env.SURVEY_TEST_CONSENT_VERSION || 'dev-3', contextEnabled: true,
      contextDisclosure: {
        retention: '테스트 보관 안내', access: '테스트 열람 안내', provider_terms: '테스트 Google Gemini 처리 안내',
      },
    } });
  });
  await timingPage.goto(url, { waitUntil: 'domcontentloaded' });
  const startTime = performance.now();
  await timingPage.locator('.home-copy button').click();
  await timingPage.getByRole('button', { name: '불러오는 중…' }).waitFor();
  assert.equal(await timingPage.locator('.consent-screen').count(), 0);
  assert.equal(openCompleted, false);
  initialization.resolve();
  await timingPage.locator('.consent-screen h1').waitFor();
  const consentVisibleMs = performance.now() - startTime;
  await timingPage.locator('.content[aria-busy="false"]').waitFor();
  assert.equal(openCompleted, true);
  assert.equal(await timingPage.locator('.context-processing').count(), 0);
  assert.equal(await timingPage.getByText('테스트 보관 안내').count(), 0);
  assert.equal(await timingPage.getByText('테스트 열람 안내').count(), 0);
  assert.equal(await timingPage.getByText('테스트 Google Gemini 처리 안내').count(), 0);
  assert.equal(await timingPage.locator('.consent-screen .content > p').nth(0).textContent(),
    '안녕하세요.\n성균관대학교 캡스톤설계프로젝트 팀 Untitled입니다.');
  assert.equal(await timingPage.locator('.consent-screen .content > p').nth(1).textContent(),
    '본 설문은 도슨트 설명과 작품 감상 경험에 관한 조사이며, 소요 시간은 약 5~7분입니다.');
  assert.equal(await timingPage.locator('.consent-screen .content > p').nth(2).textContent(),
    '수집된 응답은 프로젝트 연구 및 서비스 평가 목적으로 활용되며,\n연구팀만 열람하고 프로젝트 종료 후 3개월 이내에 파기합니다.');
  assert.equal(await timingPage.locator('.consent-screen .content > p').nth(3).textContent(),
    '설문 참여는 자발적이며 언제든 중단할 수 있습니다.');
  assert.equal(await timingPage.locator('.consent-screen .content > p').nth(4).textContent(),
    '진솔하게 답변해 주시면 감사하겠습니다.');
  const notice = await timingPage.locator('.consent-screen .content').innerText();
  const noticeHeight = await timingPage.locator('.consent-screen .content').evaluate(el => el.getBoundingClientRect().height);
  await timingPage.locator('.agreement').click();
  assert.equal(await timingPage.getByRole('button', { name: '동의하고 계속하기' }).isEnabled(), true);
  await timingPage.waitForTimeout(1100);
  assert.equal(await timingPage.locator('.consent-screen .content').innerText(), notice);
  assert.equal(await timingPage.locator('.consent-screen .content').evaluate(el => el.getBoundingClientRect().height), noticeHeight);
  await timingPage.getByRole('button', { name: '동의하고 계속하기' }).click();
  for (let index = 0; index < 3; index++) {
    await timingPage.locator('.choice').first().click();
    await timingPage.getByRole('button', { name: '다음', exact: true }).click();
  }
  await timingPage.locator('textarea').waitFor();
  assert.equal(await timingPage.locator('textarea').getAttribute('maxlength'), '500');
  assert.equal(await timingPage.getByRole('button', { name: '건너뛰기' }).isEnabled(), true);
  assert.equal(await timingPage.locator('.context-disclosure p').count(), 1);
  await timingPage.close();
  console.log(`Consent screen displayed after initialization in ${Math.round(consentVisibleMs)}ms.`);
  await text('müze.').waitFor();
  assert.equal(await page.locator('.home-copy h1').evaluate(el => getComputedStyle(el).fontSize), '22px');
  assert.equal(await page.locator('.home-copy h1').evaluate(el => getComputedStyle(el).fontWeight), '500');
  await page.screenshot({ path: `${directory}/home-390.png` });
  const track = page.locator('.poster-track');
  await track.focus();
  await page.keyboard.press('ArrowRight');
  await page.locator('.poster-slide:nth-child(2).active').waitFor();
  await page.waitForFunction(() => {
    const track = document.querySelector('.poster-track');
    const active = track.querySelector('.active').getBoundingClientRect();
    const viewport = track.getBoundingClientRect();
    return Math.abs(active.left + active.width / 2 - (viewport.left + viewport.width / 2)) < 2;
  });
  const touch = await page.context().newCDPSession(page);
  const swipe = async (start, end) => {
    await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: start, y: 300 }] });
    for (let i = 1; i <= 10; i++) {
      await touch.send('Input.dispatchTouchEvent', {
        type: 'touchMove', touchPoints: [{ x: start + (end - start) * i / 10, y: 300 }],
      });
    }
    await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  };
  await swipe(55, 345);
  await page.locator('.poster-slide:first-child.active').waitFor();
  await button('설문 시작하기').click();
  await heading('연구 참여 안내').waitFor();
  await checkHeader();
  await page.locator('.content[aria-busy="false"]').waitFor();
  assert.equal(await page.locator('.consent-details li').count(), 0);
  assert.equal(await page.locator('.context-processing').count(), 0);
  await page.getByText('본 설문은 도슨트 설명과 작품 감상 경험에 관한 조사이며, 소요 시간은 약 5~7분입니다.', { exact: false }).waitFor();
  assert.equal(await page.getByRole('checkbox').isChecked(), false);
  assert.equal(await button('동의하고 계속하기').isDisabled(), true);
  for (const width of [360, 375, 390, 430]) {
    await page.setViewportSize({ width, height: 844 });
    await fit();
    const consentLayout = await page.locator('.consent-screen .content').evaluate(content => {
      const agreement = content.querySelector('.agreement');
      const box = getComputedStyle(agreement);
      const title = content.querySelector('h1');
      const gapBefore = element => element.getBoundingClientRect().top -
        element.previousElementSibling.getBoundingClientRect().bottom;
      const paragraphs = [...content.querySelectorAll(':scope > p:not(.notice)')];
      const center = element => {
        const bounds = element.getBoundingClientRect();
        return bounds.top + bounds.height / 2;
      };
      return {
        gap: getComputedStyle(content).rowGap,
        top: getComputedStyle(content).paddingTop,
        title: getComputedStyle(title).fontSize,
        titleWeight: getComputedStyle(title).fontWeight,
        titleGap: gapBefore(title.nextElementSibling),
        copyGap: gapBefore(paragraphs[1]),
        agreementGap: gapBefore(agreement),
        padding: [box.paddingTop, box.paddingRight, box.paddingBottom, box.paddingLeft],
        centered: Math.abs(center(agreement.querySelector('span')) - center(agreement.querySelector('img'))) < 1,
      };
    });
    assert.deepEqual(consentLayout, {
      gap: '13px', top: '28px', title: '21px', titleWeight: '600', titleGap: 10, copyGap: 13, agreementGap: 20,
      padding: ['20px', '19px', '20px', '19px'], centered: true,
    });
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator('.agreement').click();
  assert.equal(await button('동의하고 계속하기').isEnabled(), true);
  await button('동의하고 계속하기').click();
  await heading(/어떤 경험을 하고 싶나요/).waitFor();
  assert.equal(await page.locator('.question-title').evaluate(el => getComputedStyle(el).fontSize), '18px');
  assert.equal(await page.locator('.question-title').evaluate(el => getComputedStyle(el).fontWeight), '600');
  assert.equal(await page.locator('.choice span').first().evaluate(el => getComputedStyle(el).fontWeight), '400');
  await checkHeader();
  await fit();
  await checkChoiceWidths();
  await page.screenshot({ path: `${directory}/why-390.png` });
  await choose();
  await forward();
  await heading(/어떤 이야기가/).waitFor();
  await checkChoiceWidths();
  await choose();
  await forward();
  await heading(/어느 정도 깊이/).waitFor();
  await checkChoiceWidths();
  await choose();
  const preparationStartedAt = performance.now();
  await forward();
  if (contextVersion) {
    await page.locator('textarea').waitFor();
    await button('건너뛰기').click();
    await page.locator('.preparation .top').waitFor();
    assert.equal(Math.round((await page.locator('.preparation .top').boundingBox()).height), 60);
    assert.deepEqual(await page.locator('.preparation .back').boundingBox().then(({ width, height }) => [width, height]), [44, 44]);
  }
  await page.locator('.artwork').waitFor();
  console.log(`CONTEXT skipped: preparation screen to artwork in ${Math.round(performance.now() - preparationStartedAt)}ms.`);
  assert.equal(await page.locator('textarea').count(), 0);
  assert.equal(await button('건너뛰기').count(), 0);
  await page.locator('.artwork').evaluate(image => image.decode());
  async function checkDocentParagraphs() {
    for (const width of [360, 375, 390, 430]) {
      await page.setViewportSize({ width, height: 844 });
      assert.ok(await page.locator('.viewing .docent').evaluate(docent => {
        const paragraphs = [...docent.querySelectorAll('p')];
        return docent.scrollWidth <= docent.clientWidth && paragraphs.every((paragraph, index) =>
          !index || paragraph.getBoundingClientRect().top > paragraphs[index - 1].getBoundingClientRect().bottom);
      }));
    }
    await page.setViewportSize({ width: 390, height: 844 });
  }
  await checkDocentParagraphs();
  const firstTitle = await page.locator('.art h2').textContent();
  assert.equal(await page.locator('.docent').evaluate(el => getComputedStyle(el).fontSize), '16px');
  await fit();
  await page.screenshot({ path: `${directory}/artwork-390.png` });
  await page.goBack();
  if (contextVersion) {
    const input = page.locator('textarea');
    await input.waitFor();
    await input.fill('가'.repeat(501));
    assert.equal((await input.inputValue()).length, 500);
    const entered = '가상의 시계가\n멈춰 있어요.';
    await input.fill(entered);
    const accepted = page.waitForEvent('dialog').then(dialog => dialog.accept());
    const preparing = page.waitForResponse(response => {
      const values = response.request().postDataJSON();
      return values?.action === 'prepare_attempt' && values.confirmChange && response.ok();
    });
    await Promise.all([accepted, forward()]);
    const response = await (await preparing).json();
    assert.equal(response.contextUsed, true);
    assert.equal(Object.hasOwn(response, 'contextDebug'), false);
    assert.ok(!JSON.stringify(response).includes('가상의 시계가'));
    await page.locator('.artwork').waitFor();
    await button('이전 화면').click();
    assert.equal(await input.inputValue(), entered);
    await button('이전 화면').click();
  }
  await heading(/어느 정도 깊이/).waitFor();
  await forward();
  if (contextVersion) await forward();
  await page.locator('.artwork').waitFor();
  assert.equal(await page.locator('.art h2').textContent(), firstTitle);
  await button('이전 화면').click();
  if (contextVersion) await button('이전 화면').click();
  await heading(/어느 정도 깊이/).waitFor();
  assert.equal(await page.locator('.choice.chosen').count(), 1);
  await page.locator('.choice').nth(1).click();
  if (contextVersion) await forward();
  const declined = page.waitForEvent('dialog').then(async dialog => {
    assert.match(dialog.message(), /평가와 최종 비교 응답이 초기화/);
    await dialog.dismiss();
  });
  await Promise.all([declined, forward()]);
  await button('다음').waitFor();
  const accepted = page.waitForEvent('dialog').then(dialog => dialog.accept());
  await Promise.all([accepted, forward()]);
  await page.locator('.artwork').waitFor();
  assert.equal(await page.locator('.art h2').textContent(), firstTitle);
  await forward();
  await rate('A');
  await page.locator('.viewing .artwork').waitFor();
  await checkDocentParagraphs();
  assert.notEqual(await page.locator('.art h2').textContent(), firstTitle);
  await forward();
  await rate('B');
  await checkHeader();
  await heading('최종 비교 평가').waitFor();
  assert.equal(await button('다음').isDisabled(), true);
  assert.equal(await page.getByText(/응답을 바탕으로 제공된 개인화/).count(), 0);
  await text('두 설명이 비슷했다').click();
  await page.getByLabel('두 설명이 비슷하다고 느낀 가장 큰 이유는 무엇입니까? (선택)').waitFor();
  await page.locator('textarea').fill('뒤로가기 검증용 이유');
  await button('이전 화면').click();
  await heading('설명 B 평가').waitFor();
  assert.equal(await page.locator('.scale .marked').count(), 6);
  await page.locator('.scale').first().locator('label').first().click();
  await forward();
  await heading('최종 비교 평가').waitFor();
  assert.equal(await page.locator('textarea').inputValue(), '뒤로가기 검증용 이유');
  await page.locator('textarea').fill('');
  const revealResponse = page.waitForResponse(response => response.request().postDataJSON()?.action === 'preview_attempt');
  const intentStartedAt = performance.now();
  await forward();
  const preview = await revealResponse;
  const revealed = await preview.json();
  assert.equal(revealed.surveyVersion, contextVersion ? '8' : '7');
  assert.equal(Object.hasOwn(preview.request().postDataJSON(), 'context'), false);
  assert.ok(preview.request().postDataJSON().preparationFingerprint);
  assert.equal(preview.request().postDataJSON().draft.ratings.B.PP1, 1);
  assert.equal(preview.request().postDataJSON().draft.reason, '');
  await heading('서비스 이용의도').waitFor();
  await checkHeader();
  console.log(`Service intent: final-comparison click to page in ${Math.round(performance.now() - intentStartedAt)}ms.`);
  assert.equal(await page.getByText(/앞서 감상하신 설명/).count(), 0);
  await heading(/앞으로 다른 작품을 감상할 때도/).waitFor();
  const returnToComparison = page.waitForResponse(response => response.request().postDataJSON()?.action === 'preview_attempt');
  await button('이전 화면').click();
  await heading('최종 비교 평가').waitFor();
  await button('다음').click();
  const comparisonResponse = await returnToComparison;
  const comparisonState = await comparisonResponse.json();
  assert.equal(comparisonResponse.status(), 200);
  assert.ok(comparisonState.personalizedLabel);
  await heading('서비스 이용의도').waitFor();
  await checkHeader();
  assert.equal(await button('설문 제출').isDisabled(), true);
  await page.goBack();
  await heading('최종 비교 평가').waitFor();
  const historyBackToIntent = page.waitForResponse(response => response.request().postDataJSON()?.action === 'preview_attempt');
  await button('다음').click();
  assert.equal((await historyBackToIntent).status(), 200);
  await heading('서비스 이용의도').waitFor();
  await page.locator('.scale label').nth(4).click();
  assert.equal(await page.locator('.scale .marked').count(), 1);
  for (const width of [360, 375, 390, 430]) {
    await page.setViewportSize({ width, height: 844 });
    await fit();
  }
  await page.setViewportSize({ width: 390, height: 844 });
  let interruptions = 3;
  await page.route('**/api/survey', async route => {
    const values = route.request().postDataJSON();
    if (values.action === 'submit_attempt') assert.equal(Object.hasOwn(values, 'context'), false);
    if (values.action === 'submit_attempt' && interruptions > 0) {
      interruptions--;
      await route.fulfill({ status: 503, json: { error: '테스트 저장 실패' } });
    } else await route.continue();
  });
  await button('설문 제출').click();
  await page.getByRole('alert').getByText('테스트 저장 실패').waitFor();
  assert.equal(await page.locator('.scale .marked').count(), 1);
  await button('설문 제출').click();
  await heading('참여해 주셔서 감사합니다.').waitFor();
  await text('소중한 응답이 저장되었습니다.').waitFor();
  assert.deepEqual((await page.locator('.finished').innerText()).split(/\n+/).filter(line => line !== '설문 초기화'),
    ['müze.', '참여해 주셔서 감사합니다.', '소중한 응답이 저장되었습니다.']);
  assert.equal(await page.locator('.finished .completion-check').count(), 1);
  assert.equal(await page.locator('.finished button:not(.development-reset), .finished a').count(), 0);
  for (const height of [640, 844, 1024]) {
    await page.setViewportSize({ width: 390, height });
    const logo = await page.locator('.finished .brand').boundingBox();
    const content = await page.locator('.completion-message').boundingBox();
    assert.equal(logo.y, 0);
    assert.equal(logo.height, 62);
    assert.ok(Math.abs(content.y + content.height / 2 - height / 2) < 1);
    assert.equal(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight), true);
  }
  for (const width of [360, 375, 390, 430]) {
    await page.setViewportSize({ width, height: 844 });
    await fit();
    assert.equal(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight), true);
  }
  const oldSession = await page.evaluate(() => localStorage.getItem('muze-survey-local-id'));
  await reloadAndStart();
  await heading('연구 참여 안내').waitFor();
  await page.locator('.content[aria-busy="false"]').waitFor();
  assert.notEqual(await page.evaluate(() => localStorage.getItem('muze-survey-local-id')), oldSession);
  const oldResult = await page.request.post(url + '/api/survey', { data: { action: 'start', session: oldSession } });
  assert.equal((await oldResult.json()).completed, true);
  await page.locator('.agreement').waitFor();
  assert.equal(await page.getByRole('checkbox').isChecked(), false);
  await button('설문 초기화').click();
  await button('설문 시작하기').waitFor();
  const desktop = await browser.newPage({ viewport: { width: 1000, height: 850 } });
  await desktop.goto(url);
  const bounds = await desktop.locator('.poster-track').boundingBox();
  await desktop.mouse.move(bounds.x + bounds.width - 25, bounds.y + 150);
  await desktop.mouse.down();
  await desktop.mouse.move(bounds.x + 40, bounds.y + 150, { steps: 12 });
  await desktop.mouse.up();
  await desktop.locator('.poster-slide:nth-child(2).active').waitFor();
  await desktop.close();
  for (const width of [360, 430, 1024]) {
    const screen = await browser.newPage({ viewport: { width, height: 844 } });
    await screen.goto(url, { waitUntil: 'networkidle' });
    assert.equal(await screen.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.ok((await screen.locator('#root').boundingBox()).width <= 430);
    await checkPosterCover(screen);
    await screen.close();
  }
  assert.deepEqual(errors, []);
  console.log('Mobile survey completed, saved, and recovered; no horizontal overflow at 360, 390, 430 and desktop widths.');
} finally {
  await browser.close();
}
