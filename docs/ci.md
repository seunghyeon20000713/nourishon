# 백엔드 자동 테스트(CI) · 2026-11-16

## CI란

CI(Continuous Integration, 지속적 통합)는 코드를 GitHub에 올릴 때마다 클라우드의 임시 컴퓨터가 테스트를 대신 실행해 주는 장치다. 사람이 로컬에서 테스트를 깜빡해도, 깨진 코드가 `main`에 들어가면 바로 빨간 표시가 뜬다.

## 구성

파일: [`.github/workflows/backend-tests.yml`](../.github/workflows/backend-tests.yml)

```
push(main) 또는 PR
  → GitHub 임시 Ubuntu 24.04 시작
  → PostgreSQL 16·18 서비스 컨테이너를 각각 따로 실행(matrix: 16=로컬 개발, 18=Neon 외부 테스트)
  → Python 3.12.3 + requirements.txt 설치(pip 캐시 사용)
  → scripts/ci-prepare-db.py: 소유자로 마이그레이션 → 앱 역할 생성·권한 부여 → 앱 역할에 스키마 생성 권한이 없는지 확인
  → 앱 역할(nourishon_app)로 백엔드 테스트 118개 실행
  → 건너뜀이 1개라도 있으면 실패
  → 작업 종료 시 컴퓨터와 DB 폐기
```

- 비용: 공개 저장소의 GitHub 기본 실행기는 무료다. 결제 수단·외부 계정·비밀값을 사용하지 않는다.
- 권한: 워크플로에는 `contents: read`만 준다. checkout은 인증 정보를 작업 폴더에 남기지 않는다(`persist-credentials: false`).
- Action 고정: `actions/checkout` v7.0.1, `actions/setup-python` v7.1.0을 태그가 아니라 커밋 SHA로 고정했다. 태그가 다른 코드로 옮겨져도 CI가 영향을 받지 않는다.
- 같은 브랜치에서 새 push가 오면 이전 실행을 취소한다(`concurrency`).

## 설계 선택

| 선택 | 이유 | 대안과 버린 이유 |
| --- | --- | --- |
| 테스트를 권한이 좁은 앱 역할로 실행 | 실제 서버도 앱 역할로 접속한다. "권한이 좁아도 앱이 동작한다"를 매번 검증한다 | 소유자(superuser)로 실행: 설정은 간단하지만 권한 부족 문제를 놓친다 |
| 건너뜀 0 강제 | unittest는 건너뜀이 있어도 성공으로 끝난다. 환경변수 이름 오타만으로 보안 테스트 12개가 조용히 빠질 수 있다 | 건너뜀 허용: 초록 표시가 실제 검증 범위를 숨긴다 |
| DB 비밀번호를 YAML에 가짜 값으로 고정 | 실행기 안에서만 접속 가능하고 몇 분 뒤 사라지는 빈 DB다 | GitHub Secrets: 지킬 비밀이 없는데 구성만 복잡해진다 |
| 권한 부여 코드를 `backend.database.grant_app_role()`로 분리 | 로컬 `setup-local`과 CI가 같은 함수를 써서 권한 규칙이 두 벌로 갈라지지 않는다 | CI 전용 SQL을 따로 작성: 규칙이 어긋날 위험 |
| `CREATE ROLE`은 `psycopg.sql.Identifier/Literal`로 조립 | 관리 명령은 `%s` 바인딩을 지원하지 않는다. 문자열 이어붙이기 대신 라이브러리의 안전한 따옴표 처리를 쓴다 | f-string: SQL 주입 위험 |

`scripts/ci-prepare-db.py`는 테스트 코드와 같이 DB 이름이 `nourishon_test`가 아니면 멈춘다.

## 검증 (로컬, 2026-11-16)

- 기존 로컬 테스트 DB에 앱 역할로 접속: 백엔드 **118개 통과, 건너뜀 0**.
- CI 재현: 로컬 PostgreSQL 16 프로그램으로 비밀번호 인증·TCP 접속을 켠 **새 임시 DB 서버**를 만들어 워크플로 단계를 그대로 실행. DB 준비 2회 연속 성공(재실행 안전), **118개 통과, 건너뜀 0**. 확인 후 임시 서버·데이터 삭제.
  - Docker `postgres:16` 이미지로 재현하려 했으나 이 PC의 Docker 로그인 정보 도우미 오류로 이미지를 받지 못해 위 방법으로 대체했다. 실제 GitHub 실행 결과는 push 후 Actions 화면에서 확인한다.
- 안전장치 확인: DB 이름이 다르면 준비 스크립트 종료 코드 1. 테스트 DB 설정을 빼면 `OK (skipped=12)`가 나와 건너뜀 검사에 걸린다.

## 범위 밖

- ~~Playwright 브라우저 테스트~~, ~~프론트엔드 빌드·타입 검사~~ → 2026-12-09 추가(아래 'CI 확장' 참고).

## 첫 GitHub 실행에서 발견한 문제 (2026-11-16)

첫 실행(`c0392cf`)에서 127개 중 1개가 실패했다. `backend/web.py`가 파일 끝에서 `app = create_web_app()`을 실행해, **모듈을 불러오기만 해도** 실제 `frontend/dist` 빌드 폴더를 요구했다. 로컬에는 예전 빌드 폴더가 남아 있어 통과했고, Git 파일만 있는 CI 컴퓨터에는 없어서 실패했다.

- 수정: 모듈 수준 앱 생성을 없애고 `uvicorn --factory backend.web:create_web_app`으로 시작한다. 서버 동작은 같고, 불러오기 부작용만 사라진다.
- 검증: Git 파일만 있는 깨끗한 복사본에서 수정 전 코드는 같은 오류로 실패, 수정 후 127개 통과. `--factory` 서버를 로컬에서 띄워 `/api/health` 200, `/` 200, `/.env` 404 확인 후 종료.
- 교훈: 로컬에만 있는 파일(빌드 결과·데이터) 때문에 통과하는 테스트는 CI 같은 깨끗한 환경에서만 드러난다.

## PostgreSQL 16·18 두 버전 실행 (2026-11-16)

Neon 프로젝트가 PostgreSQL 18로 만들어져 로컬 개발 DB(16)와 버전이 달라졌다. 로컬을 18로 올리거나 Neon을 16으로 다시 만드는 대신, CI matrix로 같은 테스트를 두 버전에서 각각 실행한다. `fail-fast: false`로 한 버전이 실패해도 다른 버전 결과를 끝까지 본다. 공개 저장소라 실행 횟수가 늘어도 비용은 없다.

## CI 확장 — 화면 빌드·브라우저 테스트 (2026-12-09)

이제 push·PR마다 검사 4개가 돈다.

| 검사 | 파일 | 하는 일 | 비밀값 |
| --- | --- | --- | --- |
| unittest (PostgreSQL 16·18) | `backend-tests.yml` | 백엔드 테스트(건너뜀 0) | 없음 |
| typecheck + build | `frontend-checks.yml` | Node 24, `npm ci`, `npm run build`(TypeScript 타입 검사 + 배포용 빌드) | 없음 |
| playwright (chromium) | `browser-tests.yml` | 일회용 PostgreSQL 16 + API + 화면 + Chromium으로 브라우저 테스트 전체 | 식품 Release 읽기 토큰 |

### 브라우저 테스트 순서

```
push(main) 또는 같은 저장소의 PR (fork PR은 건너뜀: 비밀값을 받지 못함)
  → PostgreSQL 16 일회용 DB, 마이그레이션 + 앱 역할(백엔드 CI와 같은 스크립트)
  → 식품 정제본: 비공개 Release food-20261208b를 읽기 전용 토큰으로 받고 SHA-256이 같을 때만 배치
  → npm ci + Playwright가 고정한 Chromium 설치
  → API(8000, 앱 역할 접속) + vite(5173)를 띄우고 둘 다 응답할 때까지 최대 2분 대기
  → npx playwright test (48개)
  → 실패하면 화면 캡처·API/vite 로그를 7일 보관(가상 데이터만, 식품 파일은 넣지 않음)
```

### 비밀값 설계

| 선택 | 이유 | 대안과 버린 이유 |
| --- | --- | --- |
| CI 전용 토큰 `nourishon-ci-food-read`(식품 저장소 하나·Contents 읽기 전용·90일 만료 2027-03-09) | 새어 나가도 공개 데이터 정제본을 읽는 것 말고는 할 수 없고, 이 토큰만 폐기하면 된다 | Render 토큰 재사용: 하나가 새면 둘 다 바꿔야 함 / 개인 전체 권한 토큰: 피해 범위가 너무 큼 |
| 토큰은 Secrets `NOURISHON_CI_FOOD_TOKEN`에, 내려받기 단계 `env`에만 전달 | 다른 단계(서버·브라우저)는 토큰을 볼 수 없다. GitHub가 로그에서 값을 가린다 | 작업 전체 `env`: 테스트 코드까지 토큰에 접근 가능 |
| 태그·파일 이름·SHA-256은 YAML에 그대로 | 비밀이 아니고, 무엇을 검사했는지 코드로 남는다. Render 설정과 같게 유지 | Secrets: 지킬 비밀이 아닌데 변경 내역이 안 보임 |
| 실제 식품 자료 사용 | 테스트 48개가 '현미밥 CJ제일제당', '신라면 4건 한 줄' 같은 실제 자료 동작을 확인한다 | 가상 식품으로 재작성: 수정량이 크고 실제 자료 회귀를 못 잡음 |

**식품 자료를 바꿀 때:** Render 환경변수 3개와 함께 `browser-tests.yml`의 TAG·ASSET·SHA256도 같은 값으로 바꾼다. **토큰 만료(2027-03-09) 전에** 새로 발급해 Secrets를 교체한다.

### GitHub 실행 결과 (PR #7)

- 1차: 48개 중 1개 실패. `account.spec.ts`의 가상 계정 정리 코드가 로컬 경로 `../.venv/bin/python`을 직접 불렀는데, CI에는 `.venv`가 없었다(백엔드 CI 첫 실행 때와 같은 '로컬에만 있는 파일' 문제). 식품 내려받기·SHA-256 검사·서버 준비는 성공.
- 수정: `.venv`가 있으면 그것을, 없으면 `python`(setup-python)을 쓴다. 로컬 동작은 그대로.
- 2차: **4개 검사 모두 통과, 브라우저 48개 통과**(브라우저 작업 약 3분, 테스트 자체 1.3분). 로그에 토큰 값이 없는 것을 확인했다.
