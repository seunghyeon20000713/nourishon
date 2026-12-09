# NourishOn

[![Backend tests](https://github.com/seunghyeon20000713/nourishon/actions/workflows/backend-tests.yml/badge.svg?branch=main)](https://github.com/seunghyeon20000713/nourishon/actions/workflows/backend-tests.yml)
[![Frontend checks](https://github.com/seunghyeon20000713/nourishon/actions/workflows/frontend-checks.yml/badge.svg?branch=main)](https://github.com/seunghyeon20000713/nourishon/actions/workflows/frontend-checks.yml)
[![Browser tests](https://github.com/seunghyeon20000713/nourishon/actions/workflows/browser-tests.yml/badge.svg?branch=main)](https://github.com/seunghyeon20000713/nourishon/actions/workflows/browser-tests.yml)

**식사·운동·신체 기록을 바탕으로 근거 있는 식생활 관리를 돕는 개인 건강 비서 웹서비스**

영양사 면허를 가진 개발자가 기획부터 데이터 정제, 백엔드, 화면, 배포, 테스트 자동화까지 혼자 만들었습니다.
**"결측은 0이 아니다", "AI는 숫자를 만들지 않는다"** 처럼 영양 전문가의 기준을 코드와 테스트로 지키는 것이 이 프로젝트의 핵심입니다.

**🔗 [실제 서비스 써 보기](https://nourishon-staging.onrender.com)** · 테스트 서버라 **가상 정보만** 입력해 주세요. 무료 서버라 첫 접속에 1~2분 걸릴 수 있어요.

![NourishOn 휴대폰 화면: 체중 기록장, 식품 상세, 식사 기록, AI 건강 비서](docs/design/readme-screens.png)

---

## 핵심 포인트

| | 내용 |
| --- | --- |
| 🥗 **공공 데이터 정제** | 식약처 식품 API **341,644건**을 수집해 100g 기준 **290,871건**으로 정제했습니다. 결측과 0, g과 mL을 구분하고, 같은 이름 제품은 브랜드·중량·1회 섭취참고량으로 구분합니다. |
| 🤖 **AI 건강 비서** | 숫자는 테스트된 계산 함수가 만들고 AI는 설명만 합니다(Tool Calling). 답변 속 숫자와 진단·처방 표현은 서버가 한 번 더 검사합니다. |
| ⚡ **측정으로 개선** | 실제 서버 검색 **2.3~2.6초 → 0.81초**, 식품 조회 메모리 **514 → 59MiB**(로컬). 원인을 재고, 고치고, 다시 쟀습니다. |
| ✅ **자동 검사** | push마다 GitHub Actions가 백엔드 **205개**, 브라우저 **48개** 테스트와 화면 빌드를 실행합니다. |
| 🔐 **건강 정보 보호** | argon2 비밀번호, httponly 쿠키, CSRF 방어, SQL 매개변수 바인딩. 본인 기록만 조회되는지 테스트로 막습니다. |

## 주요 기능

| 기능 | 설명 |
| --- | --- |
| 식사 기록 | 음식 검색 → **1개·1회 참고량·g**으로 양 선택 → "오늘 점심으로 기록하기" 버튼 하나로 저장 |
| 영양 분석 | 날짜·주간·월간 합계. 기록하지 않은 날은 평균에서 빼고 "7일 중 3일 기록"처럼 표시 |
| 신체 기록 | 체중·인바디 이력과 그래프, BMI·유지 에너지·영양 참고값(출처·버전 표시) |
| 운동 | 공식 MET 기준 28종 운동 소모량 기록, 조건에 맞춘 주간 활동 계획 초안 |
| AI 건강 비서 | "오늘 어때?", "이번 주 나트륨은?" 같은 질문에 **내 기록**으로 답변. 진단·처방 질문은 거절 |
| 계정 | 가입·로그인·회원 탈퇴, 로그인 시도 제한, 프로필별 기록 분리 |

## 기술 스택

| 영역 | 사용 기술 |
| --- | --- |
| Backend | Python 3.12, FastAPI, Pydantic, psycopg(SQL 직접 작성), PostgreSQL, SQLite(식품 조회) |
| Frontend | React, TypeScript, Vite |
| Test·CI | unittest, Playwright, GitHub Actions (PostgreSQL 16·18) |
| Infra | Render(웹 서버), Neon(PostgreSQL 18), 비공개 GitHub Release(식품 자료, SHA-256 검증) |
| AI | 도구 호출 파이프라인 직접 구현, 규칙 기반 기본 모드 + Gemini(선택) |

```mermaid
flowchart LR
  U[브라우저<br/>React] --> API[FastAPI<br/>Render]
  API --> DB[(PostgreSQL<br/>Neon · 개인 기록)]
  API --> F[(SQLite<br/>식품 29만 건)]
  R[비공개 Release<br/>SHA-256 확인] -. 배포 시 내려받기 .-> F
  API --> AI[AI 건강 비서<br/>읽기 전용 도구 5개]
  AI -. 선택 .-> G[Gemini]
```

DB 표 구조와 설계 이유는 [ERD](docs/erd.md)에 정리했습니다.

## 설계와 문제 해결

각 항목의 문제 상황·대안·검증은 [면접 노트](docs/interview-notes.md)에 정리했습니다.

**1. AI가 틀린 영양 숫자를 말하지 못하게** — AI에게 기록을 통째로 주지 않고, 테스트된 계산 함수를 도구로 호출하게 했습니다. 답변에 도구 결과에 없는 숫자가 나오면 기본 설명으로 바꿉니다. 외부 AI가 멈춰도 규칙 기반 모드로 핵심 기능은 유지됩니다. ([AI 건강 비서 설계](docs/ai-assistant-plan.md))

**2. 실제 서버 검색 2.4초 → 0.81초** — 인터넷 왕복(0.3초)을 빼면 서버가 약 2초를 쓰고 있었습니다. 검색할 이름과 원본 자료가 한 표(약 300MB 파일)에 섞여 있어 검색할 때마다 큰 표를 훑는 것이 원인이었고, 13MB짜리 검색 전용 표를 분리했습니다. 결과는 바이트 단위로 같음을 확인했습니다. (면접 노트 29)

**3. 같은 이름 '현미밥' 3개, 무엇을 골라야 할지** — 사용자 피드백을 받아 종류·브랜드·중량을 보여 주고, 값이 완전히 같은 신고는 한 줄로 합쳤습니다. 단, 성분이 하나라도 다르면(정보 없음 vs 0.5g) 합치지 않습니다. (면접 노트 23~26)

**4. "100g 기준"은 사용자가 계산하기 어렵다** — 라면은 1봉지, 시리얼은 1회 참고량(30g), 국밥은 표준 1인분이 기본이 되도록 단위를 바꿨습니다. 계산식(`100g당 값 × g ÷ 100`)은 그대로 두고 화면에서 g으로만 바꿉니다. (면접 노트 26)

**5. 로컬에서만 통과하던 테스트** — CI를 붙이자 개발 PC에만 있는 파일에 기대던 테스트가 두 번 드러났습니다. 깨끗한 환경에서 매번 검사하는 이유가 됐습니다. ([CI 구성](docs/ci.md))

## 데이터·건강 정보 원칙

- **결측 ≠ 0**: 성분 정보가 없으면 0으로 채우지 않고 "누락 N개"로 표시합니다.
- **기준량 구분**: 100mL 식품은 밀도 없이 g으로 바꾸지 않습니다.
- **진단하지 않기**: 진단·처방·치료 효과를 말하지 않고, "부족해요" 대신 "참고값보다 낮게 기록됐어요"처럼 표현합니다.
- **출처 표시**: 공식 기준(KDRI 2025, WHO, 북미 DRI 등)과 서비스 자체 규칙을 구분해 표시합니다.
- **비공개 유지**: 식품 원본·인증키·개인 기록은 Git에 올리지 않고, 테스트는 가상 데이터만 씁니다.

## 테스트

| 종류 | 개수 | 실행 |
| --- | --- | --- |
| 백엔드 | 205 | PostgreSQL 16·18에서 실행, 건너뛴 테스트가 있으면 실패 처리 |
| 브라우저 | 48 | 실제 식품 자료 + Chromium, 휴대폰(390px)·데스크톱 화면 |
| 화면 빌드 | — | TypeScript 타입 검사 + 배포용 빌드 |

2026-12-09 GitHub Actions 기준입니다.

<details>
<summary><b>로컬에서 실행하기</b></summary>

WSL(Ubuntu) 기준, 프로젝트 루트에서 실행합니다. 식품 정제본과 로컬 PostgreSQL이 필요합니다([설치 안내](docs/accounts-and-storage.md)).

```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -B -m uvicorn backend.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

```bash
bash scripts/frontend.sh dev
```

화면은 http://127.0.0.1:5173 에서 열립니다. 테스트 실행 방법은 [CI 구성](docs/ci.md)과 [로컬 API 안내](docs/local-api.md)를 참고하세요.

</details>

## 문서

| 주제 | 문서 |
| --- | --- |
| 설계 결정과 면접 정리 | [면접 노트](docs/interview-notes.md) · [ERD·데이터 구조](docs/erd.md) · [프로젝트 한눈에 보기](docs/project-overview.md) |
| 데이터 | [전체 수집](docs/full-api-collection.md) · [정제 규칙](docs/full-data-normalization.md) · [식품 자료 배포](docs/deployment/food-data-release.md) |
| AI 건강 비서 | [설계](docs/ai-assistant-plan.md) · [Gemini 연결과 약관](docs/ai-assistant-gemini.md) · [10문항 평가](docs/ai-assistant-eval-2026-12-07.md) |
| 화면 개선 기록 | [전체 화면 점검](docs/design/redesign-2026-11/README.md) · [음식 기록 화면](docs/design/meal-screen/README.md) |
| 배포·운영 | [Render·Neon 배포](docs/deployment/render-test-environment.md) · [CI 구성](docs/ci.md) · [남은 과제](docs/backlog.md) |
