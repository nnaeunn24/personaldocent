// 화면에 보이는 문구입니다. 문자열 안에 \n은 줄바꿈, \n\n은 빈 줄입니다.
// 아래 배열의 첫 번째 값(문항 ID·응답 코드)은 저장에 사용하므로 그대로 두세요.

// 홈과 브라우저 탭
export const homeCopy = {
  tabTitle: 'müze. · 작품 감상 설문',
  brand: 'müze.',
  title: 'müze. 사용자 경험 평가',
  subtitle: '도슨트 설명 및 작품 감상 경험에 관한 설문',
  galleryLabel: '홈 이미지 모음',
  posters: [
    { src: '/assets/home-poster-1.jpg' },
    { src: '/assets/home-poster-2.jpg', position: 'left center' },
  ],
};

// 공통 헤더와 버튼
export const buttons = {
  start: '설문 시작하기',
  loading: '불러오는 중…',
  saving: '저장 중…',
  next: '다음',
  previous: '이전',
  previousScreen: '이전 화면',
  skip: '건너뛰기',
  submit: '설문 제출',
  restore: '저장된 응답 불러오기',
  resetDevelopment: '설문 초기화',
};

// WHY · WHAT · HOW
export const profileHint = '가장 가까운 답변 하나를 선택해 주세요.';
export const profile = [
  ['why', '오늘 작품을 감상하면서\n어떤 경험을 하고 싶나요?', [
    ['DISCOVERY','새로운 지식과 흥미로운 사실을 발견하고 싶어요.'],
    ['RELAXATION','일상에서 벗어나 편안하게 쉬고 싶어요.'],
    ['REFLECTION','작품을 통해 나의 경험을 돌아보고\n새로운 영감을 얻고 싶어요.'],
    ['SOCIAL','함께 온 사람과 즐겁고 의미 있는 시간을 보내고 싶어요.'],
  ]],
  ['what', '작품을 감상할 때\n어떤 이야기가 가장 궁금한가요?', [
    ['VISUAL','작품의 색채와 형태 등 시각적 특징이 궁금해요.'],
    ['MEANING','작품에 담긴 의미와 이야기가 궁금해요.'],
    ['TECHNIQUE','작품의 재료와 제작 기법이 궁금해요.'],
    ['BACKGROUND','작가의 삶과 작품이 만들어진 배경이 궁금해요.'],
  ]],
  ['how', '작품에 대한 설명을\n어느 정도 깊이 있게 듣고 싶나요?', [
    ['BASIC','작품의 핵심 내용을 쉽고 간결하게 이해하고 싶어요.'],
    ['ADVANCED','작품의 배경과 의미까지 더 깊이 있게 알아보고 싶어요.'],
  ]],
];

// CONTEXT
export const CONTEXT_SURVEY_VERSION = '8';
export const CONTEXT_MAX_LENGTH = 500;
export const contextCopy = {
  title: '오늘 작품 감상에 반영하고 싶은\n기분이나 이야기가 있나요?(선택)',
  hint: '현재의 기분이나 작품을 바라보고 싶은 관점을 자유롭게 적어주세요.',
  inputLabel: '개인적인 이야기',
  tooLong: '감상 이야기는 500자 이내로 입력해 주세요.',
  placeholder: '예: 새로운 시작에 대한 설렘, 일상에서 벗어나 편안한 시간을 보내고 싶어요.',
  footnotes: [
    '개인을 식별할 수 있는 정보나 민감한 개인정보는 입력하지 말아 주세요.',
    '입력하신 내용은 개인화 도슨트 생성 및 연구 목적으로 활용됩니다.',
  ],
  kept: '이전에 입력한 이야기가 적용되어 있습니다. 그대로 이어가거나 새로 입력해 주세요.',
  reenter: '감상 질문의 응답을 바꿨습니다. 이야기를 다시 입력하거나 건너뛰어 주세요.',
  confirmChange: '감상 질문이나 이야기를 바꾸면 달라진 설명의 평가와 최종 비교 응답이 초기화됩니다. 계속하시겠습니까?',
};

// 설명 A/B에 공통으로 사용하는 평가 문항
export const ratingCopy = {
  titleSuffix: ' 평가',
  replaySuffix: ' 다시 보기',
};
export const ratings = [
  ['PP1','이 도슨트 설명은 내가 궁금해하는 내용을 담고 있었다.'],
  ['PP2','이 도슨트 설명은 내가 원하는 감상 방식과 잘 맞았다.'],
  ['PP3','이 도슨트 설명은 나에게 맞춤화된 설명처럼 느껴졌다.'],
  ['PU1','이 도슨트 설명은 작품을 이해하고\n감상하는 데 도움이 되었다.'],
  ['CON1','이 도슨트 설명을 통해 작품 감상에 집중할 수 있었다.'],
  ['SAT1','전반적으로 이 도슨트 설명에 만족한다.'],
];

// 리커트 척도 안내. 점수 1~7은 내부 응답값이므로 그대로 둡니다.
export const scaleCopy = {
  agreement: ['전혀 그렇지 않다', '보통이다', '매우 그렇다'],
  pointSuffix: '점',
};

// 작품 감상, 다시 보기와 최종 비교
export const explanationLabels = { A: '설명 A', B: '설명 B' };
export const finalCopy = {
  title: '최종 비교 평가',
  question: '두 도슨트 설명 중 작품 감상에 전반적으로\n더 도움이 되었다고 느낀 설명은 무엇입니까?',
  groupLabel: '선호하는 설명',
  similar: '두 설명이 비슷했다',
  preferenceReason: '해당 설명을 더 선호한 가장 큰 이유는 무엇입니까?',
  similarReason: '두 설명이 비슷하다고 느낀 가장 큰 이유는 무엇입니까?',
  optional: '(선택)',
  placeholder: '', // 기존에는 비어 있던 입력창 안내입니다.
};

// 서비스 이용의도. 안내의 설명 A/B는 서버가 공개한 실제 배정을 사용합니다.

export const serviceIntentCopy = {
  title: '서비스 이용의도',
  introduction: label => `앞서 감상하신 ${label}는\n여러분의 감상 선호를 반영한 개인화 AI 도슨트입니다.`,
  question: label => `앞으로 다른 작품을 감상할 때도\n이와 같은 개인화 AI 도슨트 서비스를 이용하고 싶다.`,
};


// 설문 완료
export const completionCopy = {
  title: '참여해 주셔서 감사합니다.',
  saved: '소중한 응답이 저장되었습니다.',
};

// 작품 정보. 객체 키, 이미지 경로와 출처 URL은 식별·연결에 사용합니다.
export const artworkCopy = {
  alt: title => `빈센트 반 고흐의 《${title}》`,
  credit: year => `${year}년 · Vincent van Gogh`,
};
export const artworks = {
  bedroom: { title: '아를의 침실', year: 1888, image: '/assets/bedroom.jpg', url: 'https://www.vangoghmuseum.nl/en/collection/s0047V1962', source: '반 고흐 미술관' },
  starry_night: { title: '별이 빛나는 밤', year: 1889, image: '/assets/starry-night.jpg', url: 'https://www.moma.org/collection/works/79802', source: '뉴욕현대미술관' },
};

// 참가자에게 표시하는 오류 안내
export const clientErrors = {
  anonymousSession: '익명 세션을 열지 못했습니다.',
  connection: '연결을 확인하고 다시 시도해 주세요.',
  consentUnavailable: '지금은 참여 안내를 확인할 수 없습니다. 잠시 후 다시 시도해 주세요.',
  responseChanged: '응답 상태가 바뀌었습니다. 현재 응답을 다시 불러와 주세요.',
  actionFailed: {
    start: '지금은 설문을 열 수 없습니다. 잠시 후 다시 시도해 주세요.',
    consent: '동의를 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.',
    prepare: '작품 감상을 준비하지 못했습니다. 잠시 후 다시 시도해 주세요.',
    reveal: '비교 응답을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.',
    finish: '설문 제출을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.',
  },
  draftPending: '아직 서버에 저장되지 않은 응답이 있습니다. 연결을 확인하고 다시 시도해 주세요.',
  draftConflict: '다른 화면에서 응답이 변경되었습니다. 이 화면의 응답은 이 브라우저에 남아 있습니다.',
  discardDraft: '이 화면에서 저장하지 못한 변경을 버리고 서버 응답을 불러올까요?',
  retrySave: '저장 다시 시도',
};
