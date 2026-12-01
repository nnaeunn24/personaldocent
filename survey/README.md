# müze. 사용자 평가용 설문

기존 Streamlit과 별도로 실행하는 React + Vite 모바일 설문이다. 화면에는 설명 A/B만 표시한다. 서버는 첫 익명 세션에 작품·조건·순서를 배정하고, 참가자가 본 본문을 그대로 고정한다.

## 로컬 실행

Node 20.19+ 또는 22.12+와 Python 3.11+가 필요하다. 저장소의 `survey/`에서 두 터미널을 사용한다.

```powershell
# 터미널 1
cd survey
python -m pip install -r requirements.txt
python -m server.http
```

```powershell
# 터미널 2
cd survey
npm ci
npm run dev
```

접속 주소는 [http://127.0.0.1:5173](http://127.0.0.1:5173)이다. Python API는 8000번 포트에서 실행되고 Vite가 요청을 전달한다. 기본값은 개발 모드다. 브라우저 세션과 SQLite `.local/dev.sqlite`에 개발 응답을 저장한다. 개발 화면의 ‘설문 초기화’를 누르면 저장된 응답을 보존한 채 새 참가자 세션으로 시작한다.

## CONTEXT 로컬 개발

`survey/.env`에 다음 값을 설정하고 Python API와 Vite를 다시 시작한다.

```dotenv
SURVEY_MODE=development
SURVEY_VERSION=8
SURVEY_CONSENT_VERSION=research-v2
SURVEY_CONTEXT_ADAPTATION=on
SURVEY_HYBRID=off
SURVEY_GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_API_KEY=
```

API 키는 로컬 환경변수 또는 Git에서 제외된 `survey/.env`에 설정한다. HOW 다음에 선택 CONTEXT가 표시된다. 같은 시도에서 먼저 건너뛰어 기존 설명을 확인한 뒤 설명 A에서 CONTEXT로 돌아와 가상 입력을 넣고 변경을 확인할 수 있다. 참가자 화면과 API 응답에는 생성 디버그 정보를 표시하지 않는다.

## 파일 구조

### 로컬 CONTEXT 비교 실험

로컬 Python API를 시작하기 전에 `SURVEY_CONTEXT_LAB=on`을 프로세스 환경에 설정하고 Vite에서
[CONTEXT 비교 실험](http://127.0.0.1:5173/context-lab.html)을 연다. 실험 화면은 설문 응답을 저장하지 않는다.
연구자가 작성한 합성 입력임을 확인한 뒤 A, B, C를 하나씩 수동 실행한다. A는 기존 V8이며 길이·말투
보정이 한 번 실행될 수 있다. B와 C는 동일한 실험 프롬프트, 작품 근거와 생성 설정을 사용해 한 번씩
호출하며, B는 기존 일반화 문장, C는 입력한 합성 문장을 전달한다.
결과 카드에서 제공된 도슨트, 모델이 보고한 근거, 프롬프트와 생성 상태를 확인할 수 있다.

### VS Code에서 문구와 줄바꿈 편집

- [src/config.js](src/config.js)에서 화면별 주석을 찾는다. `homeCopy`는 홈, `profile`은 WHY·WHAT·HOW, `contextCopy`는 상황 질문과 입력창 예시다. `ratings`는 A/B 공통 평가 문항이고, `scaleCopy`는 척도 문구다. `finalCopy`는 비교 평가, `serviceIntentCopy`는 서비스 이용의도, `completionCopy`는 완료 화면, `buttons`는 공통 버튼이다.
- [src/consent.js](src/consent.js)에서 동의 화면 본문과 선택 문구를 바꾼다.
- 따옴표 안에 `\n`을 넣으면 줄이 바뀌고, `\n\n`을 넣으면 사이에 한 줄이 빈다. 예를 들어 `profile`의 WHY 제목을 `'오늘 작품을 감상하면서\n\n어떤 경험을 하고 싶나요?'`로 저장하면 기존 두 줄 사이에 빈 줄이 생긴다.
- 배열 첫 값인 `why`, `DISCOVERY`, `PP1` 같은 ID와 응답 코드는 그대로 두고 그 다음 표시 문자열을 편집한다. 동의 버전과 작품 식별 키도 표시 문구와 별개다.
- Vite 개발 서버가 실행 중이면 저장 후 브라우저에 자동 반영된다. 새로고침이 발생할 수 있으며, CONTEXT 입력칸에 아직 제출하지 않은 내용은 메모리에만 있다.

| 위치 | 내용 |
|---|---|
| `src/main.jsx`, `src/style.css` | 홈, 동의, 개인화 질문, A/B 감상·평가, 최종 비교, 서비스 이용의도와 완료 |
| `src/config.js`, `src/consent.js` | 문항·선택지, 작품 정보, 수정 가능한 동의 안내 |
| `src/api.js`, `api/survey.py`, `server/` | 익명 세션, 저장 API, 연구·개발 저장소, Hybrid 어댑터 |
| `server/general_docents.json`, `server/personalized_docents_v2.0.json`, `server/personalized_docents_v1.4.json` | 제공된 일반 번역 전문, 현재 V2.0 64건과 V1.4 백업 |
| `supabase/` | 데이터베이스 마이그레이션과 연구자 전용 CSV 추출 |
| `public/assets/` | Figma 포스터·아이콘, Freesentation, 두 연구 작품 이미지 |
| `tests/`, `server/test_study.py` | PostgreSQL, 브라우저, Python 검증 |

## Supabase 연결

현재 설문 버전 7 및 CONTEXT 버전 8의 배포 순서는 [배포 절차](DEPLOYMENT.md)를 따른다.

1. 전용 Supabase 프로젝트에서 Authentication의 Anonymous Sign-Ins를 활성화한다. 브라우저에서 로그인 화면 없이 익명 토큰을 발급받는다. [Supabase 익명 로그인 문서](https://supabase.com/docs/guides/auth/auth-anonymous)
2. 새 DB는 SQL Editor에서 001부터 [008](supabase/008_survey_v5.sql)까지 순서대로 실행한다. 007까지 적용된 DB는 008만 추가한다.
3. `.env.example`을 `survey/.env`로 복사하고 아래 값을 설정한 뒤 두 서비스를 다시 시작한다.

| 변수 | 설정 |
|---|---|
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` | 브라우저가 익명 인증에 사용할 프로젝트 URL과 공개 키 |
| `SURVEY_SUPABASE_URL`, `SURVEY_SUPABASE_SERVICE_ROLE_KEY` | 같은 프로젝트 URL과 서버 전용 secret key 또는 legacy service_role JWT |
| `SURVEY_MODE` | 프론트엔드와 백엔드가 함께 사용한다. `development`는 SQLite, `pilot`과 `research`는 Supabase에만 저장한다. |
| `SURVEY_VERSION`, `SURVEY_CONSENT_VERSION` | 현재 설문은 `SURVEY_VERSION=7` (`dev-3`)이다. CONTEXT를 활성화할 때는 버전 8 (`research-v2`)을 사용한다. 동의 버전은 `src/consent.js`와 일치해야 한다. |
| `SURVEY_CONTEXT_ADAPTATION`, `SURVEY_HYBRID`, `SURVEY_GEMINI_MODEL`, `GEMINI_API_KEY` | 로컬 개발용 생성 설정. 새 방식을 확인하려면 `SURVEY_CONTEXT_ADAPTATION=on`으로 Python을 시작한다. 기존 HYBRID는 비교용이다. 모델 기본값은 `gemini-3.5-flash-lite`이며 API 키는 서버에서만 사용한다. |

본 연구 시작 전 연구자가 확정한 동의 안내 본문을 `src/consent.js`에 넣고 동의 버전을 갱신한다. `research` 모드는 개발용 동의 버전을 거부한다. 익명 사용자의 데이터베이스 직접 접근은 막고, 서버는 Supabase가 확인한 사용자 ID에 해당하는 응답만 반환한다. 파일럿과 본 연구는 별도 배정 블록과 응답으로 저장된다.

새로고침하면 홈으로 이동한다. ‘설문 시작하기’를 누르면 연구 참여 안내를 먼저 표시하는 동안 익명 세션 확인과 시도·그룹 초기화를 진행한다. 같은 브라우저의 미완료 계정과 실험 그룹은 재사용하고, 제출을 마친 계정은 새 익명 세션으로 시작한다. 응답은 같은 문서의 메모리에 유지하다가 최종 제출에서 한 번에 저장한다. 동의 여부와 버전은 기존 참가자 컬럼에, 서버의 동의 검증 시각은 `participants.draft.consent_at`에 기록한다. 버전 7은 18문항이며, 버전 8은 HOW 다음에 선택 CONTEXT를 표시해 19문항이다. CONTEXT를 입력하지 않으면 Gemini 호출 없이 같은 프로필의 V2.0을 제공한다. 버전 5·6의 기존 응답은 삭제하지 않고 새 버전과 분리한다.

승인된 버전 8 파일럿·연구 모드는 CONTEXT 입력 시 감상 프로필 및 작품 자료와 매핑 가능한 일반화 감상 문장만 Gemini에 전달한다. 참가자 CONTEXT 원문은 외부에 전달하거나 설문 응답에 저장하지 않는다. `CONTEXT_ADAPTATION_V3`는 복구 가능한 생성 오류에 한해 한 번 더 요청한다. `generated / adapted`는 맥락을 적용한 생성 설명, `generated / profile_only`는 프로필 기준으로 새로 생성한 설명이다. 대체 시 V2.0을 제공하고 오류 코드를 비공개 스냅샷에 기록한다.

최종 비교에서 다음을 누르는 `preview_attempt`는 제출 전 A/B 평가와 비교 응답의 완전성을 서버에서 확인하고, 확정된 개인화 설명의 라벨만 반환한다. 이 확인을 건너뛰면 비교 응답을 확정하기 전에 실험 조건이 노출될 수 있으므로 호출을 유지한다. 개인화 설명과 배정은 기존 서버 스냅샷을 재사용하며, 실제 설문 응답은 최종 제출에서 한 번에 저장한다. 새로고침 시 확정 상태를 복구한다. 버전 7·8의 PU1은 작품 이해와 감상을 함께 묻는 단일 문항이며, PU3는 새 응답에 저장하지 않는다. 기존 데이터의 `pu3` 열은 제거하지 않아 과거 버전 결과를 유지하며 새 버전에서는 NULL이다. CSV의 `pu_mean`은 버전 7·8에서 PU1만 사용한다.

뒤로 이동해도 기존 설명과 평가를 유지한다. 프로필이나 CONTEXT가 실제로 바뀌고 참가자가 확인하면 개인화 설명을 다시 준비하고 해당 설명의 평가와 최종 비교를 초기화한다. 버전 8에서 HOW 다음에 CONTEXT를 표시한다.

## 연구자 CSV

Supabase에 연결된 연구자 권한의 `psql`에서 `psql -f supabase/export.psql`을 실행한다. 접속 설정은 환경이나 `pg_service.conf`에서 제공한다. 본 연구의 완료 또는 평가 확정 행을 `survey_long.csv` 및 `survey_wide.csv`로 추출한다. 최종 제출 표본은 `status = 'completed'`로 구분한다. 집계할 때 `survey_version`으로 버전을 구분한다. 버전 4의 PP는 PP1–PP3, PU는 PU1과 PU3의 평균이고 CON과 SAT는 각각 CON1과 SAT1이다. INT1은 `personalized_service_intent`에 별도 export되며, long 형식에서는 개인화 조건 행에만 표시된다. 기존 설명별 INT 열은 버전 4에서 NULL이다.

## Vercel 준비

Vercel 프로젝트와 환경별 설정은 [배포 절차](DEPLOYMENT.md)에 있다. [Vercel Python 런타임 문서](https://vercel.com/docs/functions/runtimes/python)

## 검증

```powershell
python -m unittest server.test_study
npm test
npm run build
# 로컬 Python과 Vite가 실행된 상태
node tests/mobile.e2e.js
# 버전 8 서버를 테스트할 때
$env:SURVEY_TEST_CONSENT_VERSION = 'research-v2'
node tests/mobile.e2e.js
```

브라우저 테스트는 Chrome을 사용한다. 설치 위치가 다르면 `CHROME_PATH`를 설정한다. PGlite로 PostgreSQL에서 마이그레이션을 실행해 완료 처리·배정·권한·추출 뷰를 확인한다. Supabase의 실제 익명 인증과 호스팅된 DB 연결, Vercel 런타임, 실제 Gemini 응답은 프로젝트 연결 후 파일럿에서 확인해야 한다. 파일럿에서는 무상황 API 미호출, 상황 성공·대체 기록, 참가자 분리, CSV 추출을 확인한다.

홈은 Figma의 `218:857`, 질문은 `339:1436` 외 개인화 프레임, 감상 화면은 `340:1081`을 기준으로 구현했다. 홈의 마티스 포스터와 제목은 기존 디자인을 따르고, 설문 감상 화면에서는 두 반 고흐 작품을 제시한다. 감상 화면의 오디오·채팅 영역 대신 연구용 다음 단계 버튼을 사용한다.

작품 출처 및 이미지 크레딧은 반 고흐 미술관(Amsterdam, Vincent van Gogh Foundation)과 MoMA이다. [아를의 침실 초판](https://www.vangoghmuseum.nl/en/collection/s0047V1962) · [침실 이미지 파일](https://commons.wikimedia.org/wiki/File:De_slaapkamer_-_s0047V1962_-_Van_Gogh_Museum.jpg) · [별이 빛나는 밤](https://www.moma.org/collection/works/79802) · [Freesentation](https://github.com/Freesentation/freesentation)
