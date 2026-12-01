# müze. 설문 버전 7 배포 절차

버전 7 파일럿과 본조사는 18문항이며, WHY·WHAT·HOW에 따른 V2.0과 일반 도슨트를 비교한다. 버전 8은 선택 CONTEXT를 포함해 19문항이다. 배포 단계는 연구자가 승인한 뒤 순서대로 진행한다.

## 1. 연구 참여 안내 확정

버전 7 파일럿은 동의 버전 `dev-3`을 사용한다. 수정된 버전 8 연구 참여 안내의 동의 버전은 `research-v2`이다. [src/consent.js](src/consent.js)의 `contextVersion`, 서버의 `SURVEY_CONSENT_VERSION`, `SURVEY_CONTEXT_APPROVED_CONSENT_VERSION`을 모두 승인된 문구 버전과 일치시킨다. 기존 `research-v1` 동의 기록은 보존하고 새 문구는 별도 버전으로 기록한다. 연구 모드는 개발용 동의 버전을 거부한다.

## 2. Supabase 준비

1. 기존 프로젝트라면 적용 이력과 기존 응답 백업을 확인한다. 새 프로젝트에서는 [001](supabase/001_survey.sql)부터 [013](supabase/013_preview_attempt_recovery.sql)까지 번호 순서로 SQL을 적용한다. 기존 프로젝트에서는 미적용 SQL만 실행한다. 초기 013이 이미 적용된 DB에서는 `survey_attempt`의 복구 분기에 `participant.revision` 확인이 포함되어 있는지 확인하고, 빠진 경우 최신 013을 적용한다.
2. Authentication에서 **Anonymous Sign-Ins**를 활성화한다. 참가자는 로그인 화면 없이 익명 토큰을 받는다. 진행 복구는 같은 브라우저 및 동일한 익명 세션을 기준으로 한다. [Supabase 익명 로그인](https://supabase.com/docs/guides/auth/auth-anonymous)
3. 기존 연구 테이블의 RLS 및 권한을 유지한다. 익명 토큰에 해당하는 참가자만 서버가 읽고 쓰며, 브라우저의 `anon`·`authenticated` 역할에 연구 테이블·추출 뷰·저장 RPC 접근 권한을 부여하지 않는다. 서버 전용 서비스 역할 키만 RPC 백엔드에 설정한다.
4. 008 적용 후 이전 버전 응답의 행 수가 유지되는지 확인한다. 새 6문항 응답은 버전 7/8의 별도 배정 블록으로 분리된다. 파일럿과 본조사는 별도 `study_mode`와 별도 배정 블록을 사용한다.
5. 파일럿 전 테스트 응답을 정리할 때는 SQL Editor에서 대상 참가자와 연결된 평가·비교 행을 먼저 조회한다. 승인한 참가자 ID만 사용하고, 백업과 승인 후 평가·비교 행을 참가자보다 먼저 삭제한다. 008을 사용하는 경우 해당 버전의 파일럿 참가자가 모두 정리된 뒤 남은 파일럿 배정 블록을 비울 수 있다. 009부터 버전 5는 참가자 현황을 기준으로 배정한다. `auth.users`, 본조사 응답, 다른 버전의 응답과 DB 구조는 유지한다.
6. 승인 후 008까지 적용된 프로젝트의 SQL Editor에서 [009_balanced_assignments.sql](supabase/009_balanced_assignments.sql)을 한 번 실행한다. 신규 버전 5 이상 참가자는 완료 인원과 최근 30분 동안 활동한 미완료 인원의 합이 가장 적은 그룹에 배정된다. 합이 같으면 완료 인원이 적은 그룹을 우선하고, 그래도 같으면 무작위로 고른다. 기존 참가자는 기존 그룹으로 계속 참여한다. [group_status.sql](supabase/group_status.sql)로 파일럿·본조사의 배정, 완료, 진행, 장기 미완료 및 완료율을 조회한다. 활동 시각이 없는 기존 응답은 시작 시각과 평가 확정 시각 중 더 최근 시각으로 분류한다.

## 3. Vercel 프로젝트 설정

Root Directory를 `survey`, Framework를 **Vite**, Build Command를 `npm run build`, Output Directory를 `dist`로 지정한다. 기존 `vercel.json`과 `api/survey.py`를 함께 포함한다. 현재 설문에는 생성 런타임을 번들링할 필요가 없다. [Vercel 프로젝트 설정](https://vercel.com/docs/project-configuration/project-settings) · [Vite 설정](https://vercel.com/docs/frameworks/frontend/vite)

| 환경변수 | 값 |
|---|---|
| `VITE_SUPABASE_URL` | Supabase 프로젝트 URL |
| `VITE_SUPABASE_PUBLISHABLE_KEY` | 동일 프로젝트의 공개 publishable key |
| `SURVEY_SUPABASE_URL` | 동일 Supabase 프로젝트 URL |
| `SURVEY_SUPABASE_SERVICE_ROLE_KEY` | 서버 전용 secret key 또는 legacy `service_role` JWT |
| `SURVEY_MODE` | 파일럿 환경은 `pilot`, 본조사 환경은 `research` |
| `SURVEY_VERSION` | `7` (CONTEXT 버전은 `8`) |
| `SURVEY_CONSENT_VERSION` | 버전 7 파일럿은 `dev-3`, 수정된 버전 8 안내는 `research-v2` |
| `SURVEY_HYBRID`, `SURVEY_CONTEXT_ADAPTATION` | 둘 다 `off` |
| `GEMINI_API_KEY` | 배포 환경에서 비워 둔다 |

Vercel의 **Settings → Environment Variables**에서 참가자가 접속할 환경에 변수들을 설정한다. 같은 주소를 본조사까지 사용하려면 파일럿에서도 Production 환경에 설정하고, Preview를 쓰면 별도로 범위를 지정한다. 모드는 Vite 빌드와 Python 실행 모두에 사용되므로 변경 후 새 배포가 필요하다. 서비스 역할 키는 서버 전용 환경변수로만 설정한다. [Vercel 환경변수](https://vercel.com/docs/environment-variables)

## 4. GitHub push 전 확인

1. `git status --short`와 스테이징 차이를 확인한다. 승인본 동의문, 설문 소스, 일반 도슨트 2개, V2.0 JSON, 008 마이그레이션과 배포 문서가 배포 대상에 포함되는지 확인한다.
2. `.env` 파일, API 키, DB 덤프·CSV, 로컬 SQLite, 테스트 스크린샷, `node_modules` 및 생성 빌드 산출물이 스테이징되지 않았는지 확인한다.
3. [README의 로컬 테스트](README.md#검증)를 통과한 뒤 push를 승인받는다. 연결된 브랜치의 push가 자동 배포를 시작할 수 있으므로 Vercel의 Git 연결과 환경을 함께 확인한다.

## 5. 배포 후 파일럿 검증

1. 파일럿 URL을 로그인되지 않은 브라우저와 외부 모바일 네트워크에서 연다. 연구 참여 안내, WHY → WHAT → HOW → 대기 화면 → 설명 A 전환을 확인한다. 파일럿 배너, CONTEXT 입력, 개발 전용 초기화는 표시되지 않아야 한다. 필요하면 배포 보호 설정에서 외부 참가자의 접근 가능 여부를 확인한다.
2. 뒤로가기에서 응답이 유지되고 새로고침은 홈으로 이동하는지 확인한다. 미완료 참가자는 시작 버튼으로 이어갈 수 있고, 완료 후 시작 버튼으로 다시 들어가면 새 세션의 동의 화면이 열린다. 버전 7/8의 설명 A/B 평가가 각각 6문항인지와 다시 보기를 확인하고, 최종 비교를 확정할 때 처음으로 개인화 라벨이 표시되는지 확인한다. 서비스 이용의도 제출 후 완료 화면과 같은 세션에서의 중복 제출 방지를 확인한다.
3. 파일럿 스냅샷에서 버전 `5`, 모드 `pilot`, `context_used = false`, 개인화 도슨트 버전 `2.0.0`, `generation_method = 'precomputed'`, `generation_api_calls = 0`을 확인한다. 그룹별 현황을 조회해 배정이 버전과 모드별로 집계되는지도 확인한다. 모바일 360–430px에서도 문항, 작품과 버튼을 확인한다.
4. 파일럿을 종료한 후 수정 사항과 연구자가 승인한 동의문을 반영한다. 같은 Vercel 프로젝트의 Production 환경에서 `SURVEY_MODE=research`와 승인본 `SURVEY_CONSENT_VERSION`을 설정하고 새로 배포한다. 같은 주소에서 새 흐름이 제공되는지 확인한 후 주소를 공유한다. 기존 파일럿 응답과 본조사 응답은 서로 다른 모드로 유지된다.

## 6. 응답 CSV 추출

`survey/`에서 연구자 DB 접속을 설정한 `psql`로 `psql -f supabase/export.psql`을 실행한다. `survey_long.csv`와 `survey_wide.csv`에는 확정 또는 완료된 `research` 응답만 포함된다. 최종 분석은 `survey_version = '8'`와 `status = 'completed'`를 함께 적용한다. 파일럿 확인이 필요하면 별도 쿼리에서 `study_mode = 'pilot'`로 조회한다. 조사 데이터 추출 파일에는 직접 DB 권한이 필요하며, 연구 저장소에만 보관한다. 이전 버전과 모드의 응답은 삭제하지 않는다.

## 7. 선택 CONTEXT를 포함하는 버전 8

개인정보 처리 및 연구 참여 안내가 확정되기 전에는 공개 파일럿을 버전 7·`dev-3`으로 운영한다. 버전 8은 19문항이며 자유서술 처리와 일반화된 감상 관점의 Gemini 전송을 안내한다. 버전 7·8은 기존 버전 5·6 데이터와 분리된다.

009 적용 후 [010_context_v6.sql](supabase/010_context_v6.sql)을 적용한다. 010은 버전 5 응답과 보안 정책을 유지하고 버전 6의 CONTEXT 저장과 동시 생성 방지, Long·Wide 추출을 추가한다. 기존 버전 6의 원문은 `participants.context_text`에서 조회할 수 있다. [012](supabase/012_survey_v7.sql)은 새 버전 7·8의 PU1 단일 문항 저장과 버전별 CSV 평균을 적용하며 기존 PU3 열과 응답은 유지한다. 새 버전의 PU3는 NULL이고 `pu_mean`은 PU1만 사용한다. 평가 스냅샷은 생성 방법, 반영 상태, 모델, 소요 시간, 실패 및 대체 정보를 제공한다. CONTEXT를 포함한 CSV는 승인된 연구자만 추출하고 보관한다.

실제 입력을 활성화하기 전에 아래 내용을 연구자가 확인한다.

- 운영 Gemini API는 무료 티어를 사용한다. Vercel의 접속 국가 판정과 참여 동의 확인을 적용해 한국 내 만 18세 이상에게 파일럿을 제공한다.
- 캡스톤 프로젝트 종료 후 3개월 동안 Supabase의 연구 데이터와 내려받은 Long·Wide CSV를 보관한 뒤 연구팀이 삭제한다. 연구 데이터 열람은 팀 Untitled 연구팀 구성원 3명으로 제한한다.
- CONTEXT 입력 원문은 로컬에서 일반화하며 Gemini에 보내거나 응답 저장소에 기록하지 않는다. Gemini에는 감상 질문 선택값, 작품 근거 자료와 생성된 설명이 전달된다. 원문이 일반화되지 않으면 감상 맥락 없이 프로필과 작품 자료만으로 생성한다. 전송 자료의 보관·서비스 개선 이용 여부는 실제 Google 계정과 모델의 현재 약관을 확인해 승인 문구에 반영한다. 이전 무료 티어 안내를 현재 정책으로 간주하지 않는다.

`src/consent.js`의 `contextVersion`, `SURVEY_CONSENT_VERSION`, `SURVEY_CONTEXT_APPROVED_CONSENT_VERSION`을 모두 승인된 안내 버전 `research-v2`와 맞춘다. `SURVEY_VERSION=8`, `SURVEY_CONTEXT_ADAPTATION=on`, `SURVEY_HYBRID=off`, `SURVEY_GEMINI_MODEL=gemini-3.5-flash-lite`를 설정한다. 보관·열람·제공자 정책 값이 누락되면 버전 8 시작 요청은 계속 차단된다. 화면에는 `src/consent.js`의 통합 안내가 표시되며, 별도 CONTEXT/Gemini 제목 영역은 표시하지 않는다. 운영 재개 전 실제 Google 계정·모델의 데이터 처리 조건이 연구팀이 승인한 안내와 일치하는지 확인한다. `GEMINI_API_KEY`는 Vercel 서버 환경변수로만 등록한다. 연구 모드는 개발 동의 버전을 거부한다.

같은 주소에서 버전을 전환할 경우 새 빌드를 배포한다. 공개 전 가상 CONTEXT로 미입력 시 호출 0회, 정상 생성, 제한 또는 실패 시 동일 프로필 V2.0 대체, 원문 저장 열이 비어 있고 생성 상태가 기록되는지 확인한다. 본조사 분석 시 버전 8만 선택하고 파일럿은 계속 `study_mode`로 제외한다.

## 8. 최종 제출 일괄 저장

010까지 적용된 프로젝트의 Supabase SQL Editor에서 [011_atomic_submission.sql](supabase/011_atomic_submission.sql) 전체를 한 번 실행한 뒤 새 프론트엔드와 Python API를 같은 배포로 올린다. 011은 기존 테이블에 현재 시도 식별자와 비공개 설명 스냅샷을 추가하고 서버 전용 RPC를 생성한다. 기존 완료 응답과 추출 뷰는 유지한다. 환경변수를 추가할 필요가 없다.

재접속하면 홈에서 새 시도를 시작한다. 이용 가능한 익명 계정과 미완료 참가자의 그룹은 재사용하며, 이전 시도의 브라우저 입력은 복구하지 않는다. 같은 문서에서 뒤로 가거나 제출 실패 후 다시 시도할 때는 메모리의 입력이 유지된다. 최종 제출 전에는 배정, 제공 설명과 동의 검증 시각 등 필요한 정보만 서버에 기록한다. 버전 8에서는 새 응답의 원문 저장 열을 비워 두고 입력 여부와 생성 상태를 기록한다.

배포 직후 기존 공개 URL을 모바일로 열어 동의 및 중간 단계에서 저장 요청이 발생하지 않는지 확인한다. 가상 응답을 최종 제출한 뒤 V5 파일럿 참가자 1행, A/B 평가 2행, 최종 비교 1행을 Supabase에서 확인한다.
