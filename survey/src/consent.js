
// 연구 안내 및 참여 동의
// version은 서버의 동의 버전과 일치해야 합니다.
export const consent = {
  version: 'dev-2',
  contextVersion: 'dev-3',

  contextDetails: [
    '예상 소요 시간: 약 5~7분',
    '참여 대상: 국내 만 18세 이상',
    '수집 항목: 감상 선호, 선택적 자유서술 및 평가 응답',
    '활용 목적: 캡스톤설계프로젝트 및 서비스 평가',
  ],

  contextParticipation: '자유서술은 선택 사항이며, 개인정보는 입력하지 말아 주세요.',

  contextUse: '입력 원문은 연구팀에 저장되며, 일반화된 감상 맥락만 Google Gemini에 전달될 수 있습니다. 전달된 내용과 생성 결과는 해당 서비스의 품질 개선 및 검토에 활용될 수 있습니다.',

  contextPrivacy: '개인 식별 정보, 민감정보 및 타인의 개인정보는 입력하지 말아 주세요.',

  eligibility: '본 설문은 국내 만 18세 이상을 대상으로 합니다.',

  contextRetention: '보관 및 파기',
  contextAccess: '열람 권한',
  contextProvider: 'Google Gemini 데이터 처리',

  title: '설문 참여 안내',

  introduction: [
    '안녕하세요. 성균관대학교 캡스톤설계프로젝트 팀 Untitled입니다.',
    '본 설문은 개인화 AI 도슨트 서비스와 작품 감상 경험을 평가하기 위해 진행됩니다.',
  ],

  detailsTitle: '설문 안내',

  details: [
    '예상 소요 시간: 약 5~7분',
    '수집 항목: 작품 감상 선호 및 도슨트 이용 경험에 대한 응답',
    '활용 목적: 캡스톤설계프로젝트 및 서비스 평가',
  ],

  closing: [
    '설문 참여는 자발적이며 언제든 중단할 수 있습니다.',
    '참여해 주셔서 감사합니다.',
  ],

  agreement: '위 안내 내용을 확인하였으며,\n참여 조건을 충족하고 설문 참여에 동의합니다.',

  continueLabel: '동의하고 계속하기',
  pilotNotice: '파일럿 모드',
  developmentNotice: '개발용 테스트 모드',
  developmentContextSuffix: ' · 감상 맥락 테스트 문항 1개 추가',
  versionMismatch: '참여 안내 버전 설정을 확인해 주세요.',
};
