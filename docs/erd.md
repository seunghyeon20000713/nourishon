# ERD — NourishOn 데이터 구조

> 2026-12-09 기준. 마이그레이션 `backend/migrations/001~003`을 실제 테스트 DB(PostgreSQL)에서 다시 조회해 표·열·키가 같은지 확인했다.

NourishOn은 **저장소를 두 개** 쓴다.

| 저장소 | 담는 것 | 바뀌는 때 |
| --- | --- | --- |
| **PostgreSQL** (Neon) | 회원, 로그인 세션, 프로필, 식사·체중 기록, AI 질문 횟수 | 사용자가 기록할 때마다 |
| **SQLite** (서버 안의 파일) | 공공 식품 290,871건 (읽기 전용) | 식품 자료를 새로 배포할 때만 |

## 1. 개인 기록 — PostgreSQL

```mermaid
erDiagram
  users ||--o{ sessions : "로그인"
  users ||--o{ profiles : "가진다"
  users ||--o{ assistant_usage : "하루 질문 수"
  profiles ||--o{ meals : "식사 기록"
  profiles ||--o{ body_measurements : "체중·인바디"

  users {
    uuid id PK
    text username UK "아이디"
    text password_hash "argon2"
    timestamptz created_at
  }
  sessions {
    text token_hash PK "토큰 원문이 아닌 SHA-256"
    uuid user_id FK
    text csrf_token
    timestamptz expires_at "8시간"
  }
  profiles {
    uuid id PK
    uuid user_id FK
    text nickname "1~20자"
    int revision "동시 수정 감지"
    jsonb settings "나이·키·활동 등"
    jsonb estimate "BMI·유지 에너지 계산 결과"
    jsonb exercise_input
    jsonb exercise_plan
    jsonb activity_records "운동 기록 스냅샷"
  }
  meals {
    uuid profile_id PK,FK
    uuid id PK
    date eaten_on
    text kind "아침·점심·저녁·간식"
    jsonb calculation "당시 식품·섭취량·영양 합계"
    int position "화면 순서"
  }
  body_measurements {
    uuid profile_id PK,FK
    uuid id PK
    date measured_on
    numeric weight_kg "0보다 큼"
    jsonb composition "골격근량·체지방 등(없으면 비움)"
    int position
  }
  assistant_usage {
    uuid user_id PK,FK
    date day PK
    int questions "질문 원문은 저장 안 함"
    int fallbacks
  }
```

연결선이 없는 표 2개:
- `auth_attempts(bucket PK, attempts, window_end)` — 로그인·가입 시도 횟수. **로그인 전**에 쓰이므로 회원과 연결하지 않는다. `bucket`은 IP·아이디를 SHA-256으로 바꾼 값이라 원래 값이 남지 않는다.
- `schema_migrations(version PK, applied_at)` — 어떤 마이그레이션까지 적용했는지 기록(현재 1·2·3).

**모든 연결은 `ON DELETE CASCADE`**: 회원 탈퇴 시 `users` 한 줄을 지우면 세션·프로필·식사·체중·질문 횟수가 DB가 알아서 함께 지워진다. 코드에서 표마다 지우다 하나를 빠뜨리는 실수를 구조로 막았다.

## 2. 식품 조회 — SQLite (읽기 전용)

```mermaid
erDiagram
  food_index ||--|| foods : "같은 position"
  food_index {
    int position PK
    text name "검색용 이름(띄어쓰기 제거)"
    text segments "밑줄 뒤 단어"
    int kind "음식·원재료·가공 순서"
    int dup "같은 값 묶음 번호(64비트 지문)"
  }
  foods {
    int position PK
    text code UK "식품코드"
    text payload "원본 JSON 전체"
  }
```

검색은 작은 `food_index`(12.7MB)에서만 하고, 화면에 보일 몇 줄만 `foods`(233.5MB)에서 꺼낸다 → 실제 서버 검색 2.4초 → 0.81초([면접 노트 29](interview-notes.md)).

`meals.calculation` 안의 `food_code`가 식품코드를 가리키지만 **두 저장소 사이에 외래 키는 없다.** 이유는 아래 2번.

## 설계 선택과 이유

| 선택 | 이유 | 대안과 버린 이유 |
| --- | --- | --- |
| 1. 식사·운동 기록에 **계산 결과를 통째로 저장**(스냅샷) | 식품 자료가 갱신돼도 과거 기록의 영양 값과 출처가 바뀌지 않아야 한다. 같은 식품·양이면 다시 계산하지 않고 그대로 둔다 | 식품코드·g만 저장하고 볼 때마다 계산: 자료 갱신 시 과거 기록이 조용히 달라짐 |
| 2. 개인 기록 DB와 식품 DB 분리 | 식품은 29만 건·읽기 전용·배포 때만 교체, 개인 기록은 작고 자주 바뀜. 성격이 다르다 | 식품을 PostgreSQL에 넣기: 무료 Neon 저장 용량을 식품이 대부분 차지하고 교체가 번거로움 |
| 3. 신체 정보·계산 결과는 `jsonb` | 입력 항목(인바디 선택값 등)이 자주 늘었고, 결측을 0이 아닌 '없음'으로 그대로 둘 수 있다. Pydantic이 저장 전에 형식을 검사 | 항목마다 열: 항목이 늘 때마다 마이그레이션 필요 |
| 4. `revision`으로 동시 수정 감지 | 휴대폰·PC에서 동시에 고치면 나중 저장이 앞 저장을 덮을 수 있다. 번호가 다르면 409로 막고 다시 불러오게 한다(낙관적 잠금) | 잠금 없음: 기록이 조용히 사라질 수 있음 |
| 5. 세션은 토큰의 해시만 저장 | DB가 유출돼도 해시로는 로그인할 수 없다 | 토큰 원문 저장: 유출 즉시 다른 사람으로 로그인 가능 |
| 6. AI 질문은 **횟수만** 저장 | 건강 질문 원문은 민감 정보. 하루 제한에 필요한 것은 횟수뿐 | 대화 기록 저장: 개인정보 보관 부담 |
| 7. 식사·체중의 키는 `(profile_id, id)` | 기록 id는 화면이 만들기 때문에, 프로필 범위 안에서만 유일하면 된다. 다른 사람 기록과 섞일 수 없다 | 전역 id만: 화면이 만든 id를 그대로 믿어야 함 |

## 알려진 한계와 다음 개선

- **저장할 때 프로필의 식사·체중 기록을 모두 지우고 다시 넣는다.** 한 트랜잭션 안이라 중간에 실패해도 반만 저장되지는 않고, 바뀌지 않은 기록은 스냅샷을 그대로 유지한다. 하지만 기록이 수천 건으로 늘면 느려진다. 사용자가 늘면 "바뀐 기록만 추가·수정·삭제하는 API"로 바꾸는 것이 다음 단계다.
- 운동 기록(`activity_records`)은 별도 표가 아니라 프로필 안의 `jsonb` 배열이다. 날짜별 조회·통계가 많아지면 식사처럼 별도 표로 옮긴다.
- `jsonb` 안의 구조는 DB가 검사하지 않고 Pydantic이 검사한다. API를 거치지 않고 DB에 직접 쓰면 형식을 보장할 수 없다.

## 예상 면접 질문

- **Q. 왜 식사 기록에 계산 결과를 통째로 저장했나요? 정규화에 어긋나지 않나요?**
  A. 정규화로 중복을 없애는 것보다 **과거 기록이 바뀌지 않는 것**이 더 중요하다고 판단했습니다. 식품 자료는 식약처 갱신 때마다 값이 바뀌는데, 지난주 기록의 나트륨이 저절로 달라지면 사용자가 믿을 수 없습니다. 영수증처럼 "그때 계산한 값"을 남기는 것입니다. 대신 같은 식품·양이면 다시 계산하지 않도록 해서 불필요한 변경도 막았습니다.
- **Q. 회원 탈퇴 시 데이터는 어떻게 지워지나요?**
  A. 모든 개인 기록 표가 `users`에 `ON DELETE CASCADE`로 연결되어 있어서, 비밀번호를 다시 확인한 뒤 `users` 한 줄만 지우면 세션·프로필·식사·체중·질문 횟수가 함께 지워집니다. 로그인 시도 기록은 해시라 개인을 알아볼 수 없고 15분 뒤 의미가 없어집니다.
