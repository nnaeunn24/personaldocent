// 연구 안내 및 참여 동의. 문구 안에 \n 또는 \n\n을 넣을 수 있습니다.
// version은 서버의 동의 버전과 일치해야 합니다.
export const consent = {
  version: 'dev-2',
  contextVersion: 'dev-3',
  contextCollection: '추가 수집 항목: 선택적으로 입력하는 개인적 상황 및 자유서술 응답',
  contextUse: '자유서술 응답 원문은 도슨트 생성 및 프로젝트의 연구·서비스 평가를 위해 연구 데이터로 저장됩니다. 도슨트 생성을 위해 입력한 응답이 외부 AI 서비스인 Google Gemini에 전송됩니다. 이 문항은 건너뛸 수 있습니다.',
  contextRetention: '보관 및 파기',
  contextAccess: '열람 권한',
  contextProvider: 'Google Gemini 데이터 처리',
  title: '연구 참여 안내',
  introduction: [
    '안녕하세요. 성균관대학교 캡스톤설계프로젝트 수업을 수강하고 있는 팀 Untitled입니다.',
    '본 설문은 미술 작품에 대한 도슨트 설명과 관람객의 작품 감상 경험을 알아보기 위해 진행됩니다.',
    '참여자는 간단한 사전 질문에 응답한 후, 두 작품과 각각의 도슨트 설명을 감상하고 이에 대한 평가를 진행하게 됩니다.',
  ],
  detailsTitle: '\n설문 안내',
  details: [
    '예상 소요 시간: 약 5~7분',
    '수집 항목: 작품 감상 선호 및 도슨트 이용 경험에 대한 응답',
    '활용 목적: 캡스톤설계프로젝트의 연구 및 서비스 평가',
  ],
  closing: [
    '본 설문은 이름, 연락처 등 개인을 직접 식별할 수 있는 정보를 요청하지 않으며, 수집된 응답은 연구 목적으로 활용됩니다.',
    '설문 참여는 자발적으로 이루어지며, 참여를 원하지 않거나 진행 중 중단하고 싶은 경우 언제든지 설문을 종료할 수 있습니다.',
    '바쁘신 와중에 참여해 주셔서 감사합니다.\n',
  ],
  agreement: '위 안내 내용을 확인하였으며,\n본 연구에 자발적으로 참여하는 것에 동의합니다.',
  continueLabel: '동의하고 계속하기',
  pilotNotice: '파일럿 모드',
  developmentNotice: '개발용 테스트 모드',
  developmentContextSuffix: ' · 감상 맥락 테스트 문항 1개 추가',
  versionMismatch: '참여 안내 버전 설정을 확인해 주세요.',
};
