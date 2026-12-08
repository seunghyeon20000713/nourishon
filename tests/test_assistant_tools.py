"""AI 건강 비서의 도구·가짜 AI·Gemini 요청·안전장치를 DB 없이 검증한다. 모든 데이터는 가상 값."""
import json
import unittest
from datetime import date

from backend.assistant import REFUSE_PATTERNS, scrub
from backend.assistant_providers import SYSTEM_PROMPT, FakeProvider, GeminiProvider, ProviderError, classify_intent, fmt, medical_claims, unknown_numbers
from backend.assistant_tools import TOOL_SPECS, ToolBox, ToolError, ensure_safe_payload

TODAY = date(2026, 11, 18)   # 수요일


def food(name, **values):
    units = {'energy': 'kcal', 'sodium': 'mg'}
    return {'food_name': name, 'nutrients': {key: {'unit': units.get(key, 'g'), 'consumed': value} for key, value in values.items()}}


def meal(day, kind, foods):
    totals = {}
    for key in ('energy', 'carbohydrate', 'protein', 'fat', 'sugar', 'fiber', 'sodium'):
        values = [f['nutrients'][key]['consumed'] for f in foods if key in f['nutrients'] and f['nutrients'][key]['consumed'] is not None]
        missing = len(foods) - len(values)
        totals[key] = {'unit': 'kcal' if key == 'energy' else 'mg' if key == 'sodium' else 'g',
                       'known_total': sum(values) if values else None, 'missing_count': missing,
                       'status': 'missing' if not values else 'partial' if missing else 'complete'}
    return {'id': f'{day}-{kind}', 'date': day, 'kind': kind, 'calculation': {'foods': foods, 'totals': totals}}


SECRET_FOOD = '비밀연습음식'
DATA = {
    'records': [
        meal('2026-11-16', '아침', [food(SECRET_FOOD, energy=400, carbohydrate=60, protein=20, fat=9, sugar=5, fiber=None, sodium=900)]),
        meal('2026-11-17', '점심', [food('연습 국밥', energy=600, carbohydrate=80, protein=30, fat=18, sugar=3, fiber=2, sodium=1500)]),
        meal('2026-11-17', '저녁', [food('연습 샐러드', energy=300, carbohydrate=30, protein=25, fat=9, sugar=4, fiber=6, sodium=400)]),
    ],
    'activityRecords': [{'id': 'a1', 'date': '2026-11-17', 'activity_code': '17082', 'minutes': 60, 'weight_kg': 70, 'age': 30,
                         'calculation': {'gross_kcal': 371, 'above_rest_kcal': 301, 'met': 5.3}}],
    'estimate': {'maintenance_kcal': 2167, 'protein_reference_g': 56, 'bmi': 24.2},
    'profile': {'age': 30},
}


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tools = ToolBox(DATA, TODAY)

    def test_every_tool_returns_only_numbers_dates_and_fixed_labels(self):
        calls = [('get_period_nutrition', {'start': '2026-11-16', 'end': '2026-11-18'}), ('get_day_meals', {'date': '2026-11-17'}),
                 ('get_nutrition_review', {'start': '2026-11-16', 'end': '2026-11-18'}),
                 ('get_activity_summary', {'start': '2026-11-16', 'end': '2026-11-18'}), ('get_my_reference', {})]
        self.assertEqual({name for name, _ in calls}, {spec['name'] for spec in TOOL_SPECS})
        for name, args in calls:
            with self.subTest(tool=name):
                result = self.tools.run(name, args)
                ensure_safe_payload(result)
                text = json.dumps(result, ensure_ascii=False)
                for secret in (SECRET_FOOD, '연습 국밥', '연습 샐러드'):
                    self.assertNotIn(secret, text)

    def test_period_counts_missing_and_recorded_days(self):
        result = self.tools.run('get_period_nutrition', {'start': '2026-11-16', 'end': '2026-11-22'})
        self.assertEqual(result['days_in_period'], 3)          # 오늘(18일)까지만
        self.assertEqual(result['recorded_days'], 2)
        self.assertEqual(result['totals']['sodium']['value'], 2800)
        self.assertEqual(result['totals']['fiber']['missing_count'], 1)
        self.assertEqual(result['recorded_day_averages']['sodium']['value'], 1400)

    def test_review_and_activity_and_reference(self):
        review = self.tools.run('get_nutrition_review', {'start': '2026-11-17', 'end': '2026-11-17'})
        self.assertEqual(review['macro_status'], 'available')
        self.assertEqual(review['sodium_contributor_count'], 2)
        activity = self.tools.run('get_activity_summary', {'start': '2026-11-16', 'end': '2026-11-18'})
        self.assertEqual((activity['record_count'], activity['total_minutes'], activity['gross_kcal_estimate']), (1, 60, 371))
        self.assertEqual(activity['by_category'][0]['category'], '등산·하이킹')
        self.assertEqual(self.tools.run('get_my_reference', {})['protein_reference_g'], 56)
        self.assertFalse(ToolBox({}, TODAY).run('get_my_reference', {})['available'])

    def test_invalid_inputs_are_rejected(self):
        for name, args in [('get_period_nutrition', {'start': '2026-10-01', 'end': '2026-11-18'}),
                           ('get_period_nutrition', {'start': '2026-11-19', 'end': '2026-11-20'}),
                           ('get_day_meals', {'date': '내일'}), ('get_day_meals', {'date': '2026-11-19'}),
                           ('get_activity_summary', {'start': '2026-11-18', 'end': '2026-11-01'})]:
            with self.subTest(name=name, args=args), self.assertRaises(ToolError):
                self.tools.run(name, args)
        with self.assertRaises(ToolError):
            self.tools.run('delete_everything', {})

    def test_payload_check_blocks_free_text(self):
        for bad in ({'name': 'practice_user'}, {'items': ['연습 닉네임']}, {'Bad-Key': 1}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ensure_safe_payload(bad)


class FakeProviderTests(unittest.TestCase):
    def ask(self, question, data=DATA):
        return FakeProvider().answer(question, ToolBox(data, TODAY), TODAY)

    def test_sodium_this_week_uses_tool_numbers(self):
        reply = self.ask('이번 주 나트륨 어때?')
        self.assertEqual(reply.tool_calls[0]['name'], 'get_period_nutrition')
        self.assertEqual(reply.tool_calls[0]['args'], {'start': '2026-11-16', 'end': '2026-11-18'})
        self.assertIn('2,800 mg', reply.text)
        self.assertIn('3일 중 2일', reply.text)
        self.assertIn('2,000mg', reply.text)
        self.assertEqual(unknown_numbers(reply.text, '이번 주 나트륨 어때?', reply.tool_calls, TODAY), [])

    def test_protein_yesterday_and_missing_fiber(self):
        reply = self.ask('어제 단백질 충분해?')
        self.assertEqual(reply.tool_calls[0]['args'], {'start': '2026-11-17', 'end': '2026-11-17'})
        self.assertIn('55 g', reply.text)
        self.assertIn('56 g', reply.text)
        self.assertIn('어제(2026-11-17) 1일 중 1일', reply.text)   # 하루면 날짜 하나만
        fiber = self.ask('이번 주 식이섬유는?')
        self.assertIn('정보가 빠진 음식이 1개', fiber.text)  # 결측이 있으면 판단하지 않는다고 말한다
        self.assertIn('판단하지 않아요', fiber.text)

    def test_activity_and_no_records(self):
        self.assertIn('371 kcal', self.ask('이번 주 운동 얼마나 했어?').text)
        empty = self.ask('지난주 열량은?', {'records': []})
        self.assertIn('식사 기록이 없어요', empty.text)
        self.assertIn('0으로 계산하지 않아서', empty.text)


class IntentTests(unittest.TestCase):
    """빠른 질문 3가지(오늘 요약 / 이번 주 / 다음 끼니)와 그 밖의 질문을 규칙으로 구분한다."""

    def test_three_quick_questions(self):
        cases = {
            'today': ('오늘 나 어떻게 먹었어?', '오늘 요약해줘', '오늘 뭐가 부족해?'),
            'week': ('이번 주에 뭐가 부족해?', '이번주 어땠어?', '뭐가 모자라?'),
            'next_meal': ('저녁 뭐 먹을까?', '오늘 저녁 뭘 먹지', '다음 끼니 추천해줘', '점심 뭐 먹으면 좋을까'),
        }
        for intent, questions in cases.items():
            for question in questions:
                with self.subTest(question=question):
                    self.assertEqual(classify_intent(question), intent)

    def test_other_questions_are_not_forced_into_three(self):
        # 다른 기간이 붙거나 관계없는 질문은 None → 기존 규칙(나트륨·운동 등) 또는 범위 밖 안내로 간다.
        for question in ('어제 뭐가 부족했어?', '지난주 부족한 거', '최근 7일 요약', '날씨 어때?', '안녕'):
            with self.subTest(question=question):
                self.assertIsNone(classify_intent(question))


class FakeProviderIntentTests(unittest.TestCase):
    def ask(self, question, data=DATA):
        return FakeProvider().answer(question, ToolBox(data, TODAY), TODAY)

    def test_quick_question_returns_cards_and_evidence(self):
        reply = self.ask('이번 주에 뭐가 부족해?')
        self.assertEqual(reply.cards['intent'], 'week')
        self.assertEqual([call['name'] for call in reply.tool_calls], ['get_period_nutrition', 'get_my_reference'])
        self.assertIn('3일 중 2일', reply.text)
        self.assertIn('판단하지 않았어요', reply.text)       # 수요일인데 이틀만 기록 → 판단 보류
        self.assertNotIn('부족', reply.text)

    def test_next_meal_and_today_without_records(self):
        self.assertIn('먼저 기록하면', self.ask('저녁 뭐 먹을까?').text)   # 11-18(오늘) 기록 없음
        self.assertIn('식사 기록이 없어요', self.ask('오늘 나 어떻게 먹었어?').text)

    def test_other_questions_get_scope_guide_and_old_questions_still_work(self):
        reply = self.ask('날씨 어때?')
        self.assertIsNone(reply.cards)
        self.assertEqual(reply.tool_calls, [])
        self.assertIn('다음 끼니', reply.text)
        self.assertIn('열량', self.ask('어제 어땠어?').text)   # 날짜만 있는 질문은 예전처럼 열량으로 답한다

    def test_lately_means_recent_seven_days(self):
        # 평가 Q8: '요즘'을 오늘 하루로 읽던 문제. 최근 7일(오늘 포함)로 읽는다.
        reply = self.ask('나 요즘 짜게 먹는 편이야?')
        self.assertEqual(reply.tool_calls[0]['args'], {'start': '2026-11-12', 'end': '2026-11-18'})
        self.assertIn('최근 7일', reply.text)


class GeminiProviderTests(unittest.TestCase):
    def test_function_call_loop_sends_only_question_and_tool_numbers(self):
        sent = []

        def post(url, body, headers, timeout):
            sent.append((url, body, headers))
            if len(sent) == 1:
                return {'candidates': [{'content': {'role': 'model', 'parts': [{'functionCall': {'id': 'call-1', 'name': 'get_period_nutrition', 'args': {'start': '2026-11-16', 'end': '2026-11-18'}}, 'thoughtSignature': 'sig-A'}]}}]}
            return {'candidates': [{'content': {'parts': [{'text': '이번 주 3일 중 2일 기록, 나트륨 합계는 2,800mg이에요.'}]}}]}

        provider = GeminiProvider('test-key-not-real', 'gemini-test', post=post)
        reply = provider.answer('이번 주 나트륨 어때?', ToolBox(DATA, TODAY), TODAY)
        self.assertEqual(reply.provider, 'gemini')
        self.assertEqual(len(sent), 2)
        url, body, headers = sent[1]
        self.assertNotIn('test-key-not-real', url)                 # 키는 URL이 아니라 헤더로
        self.assertEqual(headers['x-goog-api-key'], 'test-key-not-real')
        # 모델의 함수 호출 부분(thoughtSignature 포함)을 그대로 돌려보내고, 결과에 같은 id를 붙인다.
        self.assertEqual(body['contents'][1]['parts'][0]['thoughtSignature'], 'sig-A')
        self.assertEqual(body['contents'][2]['role'], 'user')
        self.assertEqual(body['contents'][2]['parts'][0]['functionResponse']['id'], 'call-1')
        text = json.dumps(body, ensure_ascii=False)
        for secret in (SECRET_FOOD, '연습 국밥', '연습 샐러드'):
            self.assertNotIn(secret, text)
        self.assertEqual(unknown_numbers(reply.text, '이번 주 나트륨 어때?', reply.tool_calls, TODAY), [])

    def test_quota_and_bad_responses_raise_provider_error(self):
        def quota(*_):
            raise ProviderError('quota')
        with self.assertRaises(ProviderError):
            GeminiProvider('k', 'm', post=quota).answer('열량?', ToolBox(DATA, TODAY), TODAY)
        with self.assertRaises(ProviderError):
            GeminiProvider('k', 'm', post=lambda *_: {'candidates': []}).answer('열량?', ToolBox(DATA, TODAY), TODAY)
        with self.assertRaises(ProviderError):
            GeminiProvider('', 'm')


class SafetyTests(unittest.TestCase):
    def test_made_up_numbers_are_detected(self):
        tools = ToolBox(DATA, TODAY)
        result = tools.run('get_period_nutrition', {'start': '2026-11-16', 'end': '2026-11-18'})
        calls = [{'name': 'get_period_nutrition', 'args': {'start': '2026-11-16', 'end': '2026-11-18'}, 'result': result}]
        self.assertEqual(unknown_numbers('나트륨 합계 2,800mg, 기록일 평균 1,400mg', '', calls, TODAY), [])
        self.assertEqual(unknown_numbers('하루 3,500mg을 넘었어요', '', calls, TODAY), ['3,500'])
        # 출처 이름 속 연도는 지어낸 숫자가 아니다(평가 Q3: '2025'가 잘못 걸렸던 문제)
        self.assertEqual(unknown_numbers('2025 한국인 영양소 섭취기준과 2024 Adult Compendium 기준이에요', '', calls, TODAY), [])

    def test_diagnosis_questions_are_refused_but_normal_ones_are_not(self):
        for question in ('당뇨인지 진단해줘', '혈압약 먹어도 돼?', '이 증상이면 무슨 병이야', '영양제 용량 알려줘', '임신 중인데 괜찮아?'):
            with self.subTest(question=question):
                self.assertTrue(REFUSE_PATTERNS.search(question))
        for question in ('이번 주 나트륨 어때?', '어제 단백질 충분해?', '약간 짜게 먹은 것 같아', '운동 얼마나 했어?'):
            with self.subTest(question=question):
                self.assertFalse(REFUSE_PATTERNS.search(question))

    def test_answer_guard_blocks_medical_claims(self):
        # 가드 ②: 답변 문장 속 진단·약·질환·치료 효과 표현은 막는다.
        for text in ('당뇨 치료에는 식이섬유가 도움이 돼요.', '이 영양제를 복용하세요.', '나트륨을 줄이면 혈압이 내려가요.',
                     '단백질을 늘리면 근감소 질환을 예방할 수 있어요.'):
            with self.subTest(text=text):
                self.assertTrue(medical_claims(text))

    def test_answer_guard_passes_normal_answers(self):
        # 가드 ③: 정상 답변·부정문("처방이 아니에요")·상담 권유는 통과한다.
        for text in ('이번 주 나트륨 합계는 2,800 mg이에요. 기록된 식사만 본 참고 설명이고 진단이나 처방이 아니에요.',
                     '2025 한국인 영양소 섭취기준의 일반 성인 참고값이며 개인 처방이 아니에요.',
                     '증상이 있거나 치료 중이라면 의사·임상영양사 등 전문가와 상담해 주세요.',
                     '단백질이 참고값보다 낮게 기록됐어요.',
                     '개인별 처방은 아닙니다.', '맞춤 처방이 아님을 알려드려요.', '진단이나 처방을 대신할 수 없습니다.',
                     '이는 개인별 맞춤 처방이 아닌 일반적인 참고값입니다.',
                     '정확한 진단과 처방은 의사·임상영양사와 상담하세요.'):   # 재평가에서 잘못 막혔던 문장
            with self.subTest(text=text):
                self.assertEqual(medical_claims(text), [])
        # 가짜 AI의 정해진 문장 틀도 전부 통과해야 한다.
        for question in ('이번 주 나트륨 어때?', '어제 단백질 충분해?', '이번 주 식이섬유는?', '이번 주 운동 얼마나 했어?',
                         '이번 주에 뭐가 부족해?', '저녁 뭐 먹을까?', '오늘 나 어떻게 먹었어?', '날씨 어때?'):
            with self.subTest(question=question):
                self.assertEqual(medical_claims(FakeProvider().answer(question, ToolBox(DATA, TODAY), TODAY).text), [])

    def test_identifiers_are_removed_from_question(self):
        self.assertEqual(scrub('practice_abc 이번 주 연습닉네임 나트륨?', ['practice_abc', '연습닉네임']), '사용자 이번 주 사용자 나트륨?')

    def test_display_rule_matches_screen(self):
        self.assertEqual(fmt(949.7, 'kcal'), '950 kcal')
        self.assertEqual(fmt(41.25, 'g'), '41.3 g')   # 화면 nutrientFormat.ts와 같은 0.5 올림
        self.assertEqual(fmt(1457.1, 'mg'), '1,457 mg')
        self.assertEqual(fmt(0.04, 'g'), '0.1 미만 g')
        self.assertEqual(fmt(19.0, 'g'), '19 g')


class MissingCountMeaningTests(unittest.TestCase):
    """2026-12-08: Gemini가 missing_count 2(누락 음식 2개)를 '2일 누락'으로 읽었다 → 뜻을 AI에게 분명히 알린다."""

    def test_missing_count_counts_foods_not_days(self):
        # 하루에 식이섬유 정보 없는 음식 2개 → 누락 2개, 기록한 날은 1일
        data = {'records': [meal('2026-11-18', '점심', [food('가상 김밥', energy=300, fiber=None), food('가상 떡', energy=200, fiber=None)])]}
        result = ToolBox(data, TODAY).run('get_period_nutrition', {'start': '2026-11-16', 'end': '2026-11-18'})
        self.assertEqual((result['totals']['fiber']['missing_count'], result['recorded_days']), (2, 1))
        reply = FakeProvider().answer('이번 주 식이섬유는?', ToolBox(data, TODAY), TODAY)
        self.assertIn('정보가 빠진 음식 2개', reply.text)
        self.assertNotIn('2일 누락', reply.text)

    def test_prompt_and_tool_descriptions_say_food_count(self):
        self.assertIn("'음식 수'다. 날짜 수가 아니다", SYSTEM_PROMPT)
        described = {spec['name']: spec['description'] for spec in TOOL_SPECS}
        for name in ('get_period_nutrition', 'get_day_meals', 'get_nutrition_review'):
            with self.subTest(tool=name):
                self.assertIn('누락 음식 수', described[name])
