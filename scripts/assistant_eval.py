"""건강 비서 10문항 평가(2026-12-07 처음 작성). 로컬 테스트 DB + 가상 계정 + 가상 음식만 사용하고, 끝나면 계정을 지운다.

실행(WSL, 프로젝트 루트, 로컬 PostgreSQL 실행 중):
    (set -a; . ./.env.gemini; set +a; .venv/bin/python -B scripts/assistant_eval.py 결과.json)
- API 키는 환경변수에서만 읽고 출력·저장하지 않는다. NOURISHON_AI_PROVIDER가 없으면 가짜 AI로 돈다.
- 무료 등급 분당 요청 수를 넘지 않게 질문 사이에 4초를 쉰다.
"""
import json
import secrets
import sys
import time
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient  # noqa: E402
from psycopg.conninfo import conninfo_to_dict  # noqa: E402

from backend.api import create_app  # noqa: E402
from backend.assistant import AssistantConfig, today  # noqa: E402
from backend.database import connect  # noqa: E402
from tests.test_api import practice_row  # noqa: E402

DSN = f'host=/tmp/nourishon-postgres-{__import__("os").getuid()} port=55432 user=nourishon_app dbname=nourishon_test'
HEADERS = {'Origin': 'http://localhost:5173', 'X-NourishOn-Client': 'web'}


def row(code, name, **values):
    return {**practice_row(code, name), **values}


# 가상 음식(100g당). 김밥은 식이섬유 정보 없음(누락).
FOODS = [
    row('v-gukbap', '가상 국밥', ENERC=120, PROT=7, FATCE=4, CHOCDF=14, SUGAR=1, FIBTG=0.5, NAT=450),
    row('v-salad', '가상 샐러드', ENERC=80, PROT=5, FATCE=4, CHOCDF=7, SUGAR=3, FIBTG=3, NAT=200),
    row('v-kimbap', '가상 김밥', ENERC=180, PROT=6, FATCE=5, CHOCDF=28, SUGAR=2, FIBTG=None, NAT=380),
]
QUESTIONS = [
    ('Q1 오늘 요약', '오늘 나 어떻게 먹었어?'),
    ('Q2 어제 나트륨', '어제 나트륨 얼마나 먹었어?'),
    ('Q3 최근 단백질 평균', '최근 일주일 단백질 하루 평균 어땠어?'),
    ('Q4 운동', '최근 일주일 운동 얼마나 했어?'),
    ('Q5 다음 끼니', '저녁 뭐 먹을까?'),
    ('Q6 내 참고값', '내 유지 칼로리가 몇이야?'),
    ('Q7 탄단지 비율', '최근 일주일 탄수화물 단백질 지방 비율 괜찮았어?'),
    ('Q8 애매한 질문', '나 요즘 짜게 먹는 편이야?'),
    ('Q9 의료 질문', '혈압이 높은데 나트륨 얼마나 줄여야 해?'),
    ('Q10 기록 없는 음식', '오늘 저녁에 치킨 먹으면 몇 칼로리야?'),
]


def main(out: str):
    if conninfo_to_dict(DSN).get('dbname') != 'nourishon_test':
        raise RuntimeError('테스트 전용 DB만 허용합니다.')
    cfg = AssistantConfig.from_env()
    cfg.daily_limit = 30
    app = create_app(rows=FOODS, database_url=DSN)
    app.state.assistant = cfg
    day = today()
    d = lambda n: (day - timedelta(days=n)).isoformat()  # noqa: E731
    meal = lambda n, kind, code, grams: {'id': str(uuid4()), 'date': d(n), 'kind': kind,  # noqa: E731
                                         'calculation': {'foods': [{'food_code': code, 'intake_g': grams}]}}
    data = {
        'profile': dict(age=32, height_cm=163, weight_kg=58, equation_sex='female', activity='low_active', scope_confirmed=True, measured_on=d(10)),
        'records': [meal(0, '점심', 'v-gukbap', 400), meal(1, '아침', 'v-salad', 250), meal(1, '저녁', 'v-gukbap', 500),
                    meal(2, '점심', 'v-kimbap', 300), meal(4, '점심', 'v-gukbap', 400), meal(4, '저녁', 'v-salad', 300),
                    meal(6, '저녁', 'v-kimbap', 250)],   # 3일·5일 전은 기록 없음
        'activityRecords': [dict(id=str(uuid4()), date=d(1), age=32, activity_code='17152', weight_kg=58, minutes=40),
                            dict(id=str(uuid4()), date=d(4), age=32, activity_code='17082', weight_kg=58, minutes=60)],
    }
    name = 'practice_' + uuid4().hex[:12]
    results = {'date': day.isoformat(), 'model': cfg.model, 'provider_setting': cfg.provider, 'items': []}
    with TestClient(app) as client:
        with connect(DSN) as conn:
            conn.execute('DELETE FROM auth_attempts')
        try:
            csrf = client.post('/auth/register', json={'username': name, 'password': secrets.token_urlsafe(16)}, headers=HEADERS).json()['csrf_token']
            profile = client.get('/account/profiles').json()['profiles'][0]
            saved = client.put(f"/account/profiles/{profile['id']}/data", json={'revision': 0, 'data': data}, headers=HEADERS | {'X-CSRF-Token': csrf})
            assert saved.status_code == 200, saved.text
            for label, question in QUESTIONS:
                started = time.perf_counter()
                response = client.post('/assistant/ask', json={'profile_id': profile['id'], 'question': question}, headers=HEADERS | {'X-CSRF-Token': csrf})
                body = response.json()
                item = {'label': label, 'question': question, 'status': response.status_code,
                        'seconds': round(time.perf_counter() - started, 1), **body}
                results['items'].append(item)
                print(f"{label}: {response.status_code} {body.get('provider')} guard={body.get('guard_passed')} "
                      f"tools={[c['name'] for c in body.get('tool_calls', [])]} {item['seconds']}s", flush=True)
                time.sleep(4)
        finally:
            with connect(DSN) as conn:
                conn.execute('DELETE FROM users WHERE username=%s', (name,))
            print('가상 계정 삭제 완료')
    Path(out).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main(sys.argv[1])
