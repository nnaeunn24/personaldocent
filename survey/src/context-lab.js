import { profile } from './config.js';

const modes = {
  A: 'A · 기존 V8',
  B: 'B · 실험 프롬프트 + 일반화 CONTEXT',
  C: 'C · 실험 프롬프트 + 합성 CONTEXT',
};
const artworks = { bedroom: '아를의 침실', starry_night: '별이 빛나는 밤' };
const form = document.querySelector('#comparison');
const fields = document.querySelector('#fields');
const status = document.querySelector('#request-status');
const results = document.querySelector('#results');
const cards = new Map();

function element(tag, value) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  return node;
}

function field(name, title, options, initial) {
  const label = element('label', title);
  const select = element('select');
  select.name = name;
  for (const [value, text] of options) select.add(new Option(text, value));
  if (initial) select.value = initial;
  label.append(select);
  fields.append(label);
  return select;
}

field('variant', '생성 방식', Object.entries(modes));
field('artwork', '작품', Object.entries(artworks));
const defaults = { why: 'RELAXATION', what: 'MEANING', how: 'BASIC' };
for (const [key, , options] of profile) field(key, key.toUpperCase(), options, defaults[key]);
const modelSelect = field('model', 'Gemini 모델', [['', '기존 V8 기본 모델']]);

async function labRequest(values) {
  const response = await fetch('/api/context-lab', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(values),
  });
  if (response.status === 404) throw new Error('로컬 CONTEXT 실험 API가 활성화되어 있지 않습니다.');
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

document.querySelector('#list-models').addEventListener('click', async event => {
  const button = event.currentTarget;
  const message = document.querySelector('#model-status');
  button.disabled = true;
  message.textContent = 'Gemini 모델 목록을 조회하고 있습니다.';
  try {
    const { models } = await labRequest({ action: 'list_models' });
    const previous = modelSelect.value;
    modelSelect.replaceChildren(new Option('기존 V8 기본 모델', ''), ...models.map(model => new Option(model, model)));
    if (models.includes(previous)) modelSelect.value = previous;
    message.textContent = models.length
      ? `현재 키에서 실험이 지원하는 모델 ${models.length}개가 조회되었습니다. 생성 가능 여부와 할당량은 생성 시 확인됩니다.`
      : '현재 키의 목록에서 실험이 지원하는 모델을 찾지 못했습니다.';
  } catch (error) {
    message.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

function describeRegister(issues = []) {
  const labels = {
    plain_ending: '문장 끝이 검사에서 평서형으로 분류됨',
    paragraph_ending: '문단 마지막 어미가 허용 목록과 일치하지 않음',
  };
  return issues.map(issue => `${issue.paragraph}문단 · ${labels[issue.rule]}\n${issue.text}`).join('\n\n');
}

document.querySelector('#register-inspector').addEventListener('submit', async event => {
  event.preventDefault();
  const message = document.querySelector('#register-status');
  try {
    const { register_issues } = await labRequest({
      action: 'inspect_register', raw: new FormData(event.currentTarget).get('raw'),
    });
    message.textContent = describeRegister(register_issues) || '문체 검사에서 거부된 문장이 없습니다.';
  } catch (error) {
    message.textContent = error.message;
  }
});

function details(title, content) {
  const node = element('details');
  node.append(element('summary', title), content);
  return node;
}

function show(result, submittedContext) {
  const card = element('article');
  const { variant, artwork, profile: selected, visitor_context, calls, model, trace = [] } = result;
  const seconds = value => value == null ? '—' : `${value.toFixed(2)}초`;
  const tokens = key => trace.some(attempt => attempt.usage?.[key] != null) ? result[key] : '—';
  card.append(element('h2', modes[variant]),
    element('p', [artworks[artwork], selected.why, selected.what, selected.how].join(' · ')),
    element('p', `선택 모델 ${result.requested_model} · 호출 모델 ${calls ? model : '—'}`),
    element('p', `Gemini ${calls}회 · 생성 처리 시간 ${seconds(result.elapsed_seconds)}`),
    element('p', `보고된 토큰 · 입력 ${tokens('input_tokens')} · 출력 ${tokens('output_tokens')}`),
    element('p', `생성 상태 ${result.generation_status} · CONTEXT ${result.context_status}`),
    element('p', `대체 사유 ${result.failure || (result.context_status === 'profile_only' ? 'profile_only' : '—')}`),
    element('h3', `최종 제공 도슨트 · ${result.delivery_method === 'gemini' ? 'Gemini 생성' : '기존 V2.0'}`));
  for (const paragraph of result.text.split(/\n{2,}/)) card.append(element('p', paragraph));
  if (result.adaptation_summary) card.append(element('p', result.adaptation_summary));
  const context = element('div');
  context.append(element('p', `합성 입력 · ${submittedContext || '없음'}`),
    element('p', `모델 입력 · ${visitor_context || '없음'}`));
  card.append(details('비교 입력', context),
    details('모델이 보고한 작품 근거', element('pre',
      result.selected_evidence.map(unit => `${unit.id} · ${unit.content}`).join('\n') || '보고된 근거 없음')),
    details('기준 V2.0 도슨트', element('pre', result.reference)));
  trace.forEach((attempt, index) => {
    card.append(details(`프롬프트 ${index + 1}`, element('pre', attempt.prompt)));
    if (attempt.response) {
      const raw = element('div');
      const usage = attempt.usage ?? {};
      raw.append(element('p', `API 응답 ${seconds(usage.elapsed_seconds)} · 입력 ${usage.input_tokens ?? '—'} · 출력 ${usage.output_tokens ?? '—'}`));
      if (attempt.validation?.failure) raw.append(element('p', `검사 실패 · ${attempt.validation.failure}`));
      const issues = describeRegister(attempt.validation?.register_issues);
      if (issues) raw.append(element('pre', issues));
      raw.append(element('pre', attempt.response));
      card.append(details(`실제 Gemini 원응답 JSON ${index + 1}`, raw));
    }
  });
  cards.set(JSON.stringify([variant, result.requested_model, artwork, selected, submittedContext]), card);
  results.replaceChildren(...cards.values());
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  const fields = new FormData(form);
  const button = event.submitter;
  if (!button || button.disabled) return;
  button.disabled = true;
  status.textContent = '선택한 방식으로 도슨트를 준비하고 있습니다.';
  const context = fields.get('context');
  try {
    const result = await labRequest({
      variant: fields.get('variant'),
      artwork: fields.get('artwork'),
      profile: Object.fromEntries(profile.map(([key]) => [key, fields.get(key)])),
      model: fields.get('model') || undefined,
      context,
      syntheticConfirmed: fields.has('syntheticConfirmed'),
    });
    show(result, context);
    status.textContent = '결과가 준비되었습니다.';
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
