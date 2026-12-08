"""건강 비서 빠른 질문 3가지의 결과 카드를 DB 없이 검증한다. 모든 데이터는 가상 값."""
import unittest
from datetime import date

from backend.assistant_cards import MESSAGES, NEXT_MEAL_NOTE, build_cards
from backend.assistant_tools import ToolBox
from tests.test_assistant_tools import food, meal

TODAY = date(2026, 11, 18)   # 수요일 → 이번 주는 11-16(월)~11-18
ESTIMATE = {'maintenance_kcal': 2167, 'protein_reference_g': 56}


def full(day, kind, **values):
    return meal(day, kind, [food('가상 음식', **{'carbohydrate': 50, 'fat': 10, 'sugar': 3, **values})])


def cards(intent, records, estimate=ESTIMATE):
    result = build_cards(intent, ToolBox({'records': records, 'estimate': estimate}, TODAY).run, TODAY)
    return result, {card['key']: card for card in result['cards']}


class TodayCardTests(unittest.TestCase):
    def test_complete_record_is_compared_with_four_references(self):
        result, by_key = cards('today', [full('2026-11-18', '점심', energy=600, protein=20, fiber=5, sodium=2100)])
        self.assertEqual((result['intent'], result['basis_date'], result['recorded_days']), ('today', '2026-11-18', 1))
        self.assertEqual(list(by_key), ['energy', 'protein', 'fiber', 'sodium'])
        self.assertEqual((by_key['energy']['percent'], by_key['energy']['status']), (28, 'estimate'))   # 600/2167
        self.assertEqual((by_key['protein']['percent'], by_key['protein']['status']), (36, 'low'))       # 20/56
        self.assertEqual((by_key['fiber']['percent'], by_key['fiber']['status']), (20, 'low'))           # 5/25
        self.assertEqual((by_key['sodium']['percent'], by_key['sodium']['status']), (105, 'high'))       # 2100/2000
        self.assertEqual(by_key['protein']['message'], '참고값보다 낮게 기록됐어요.')
        # 출처 짝(2026-12-08 수정): 단백질·유지 에너지는 KDRI가 아니다. KDRI는 탄단지 비율에만 쓴다.
        self.assertIn('HealthLink BC', by_key['protein']['source'])
        self.assertIn('북미 DRI', by_key['energy']['source'])
        self.assertNotIn('한국인 영양소 섭취기준', by_key['protein']['source'] + by_key['energy']['source'])

    def test_no_records_today_is_not_zero(self):
        result, by_key = cards('today', [full('2026-11-17', '점심', energy=600, protein=20, fiber=5, sodium=900)])
        self.assertEqual(result['recorded_days'], 0)
        for card in by_key.values():
            with self.subTest(key=card['key']):
                self.assertEqual(card['status'], 'no_records')
                self.assertIsNone(card['value'])     # 기록 없는 날을 0으로 채우지 않는다
                self.assertIsNone(card['percent'])

    def test_missing_nutrient_is_held_not_compared(self):
        _, by_key = cards('today', [full('2026-11-18', '점심', energy=600, protein=20, fiber=None, sodium=900)])
        self.assertEqual((by_key['fiber']['status'], by_key['fiber']['percent'], by_key['fiber']['missing_count']), ('hold_missing', None, 1))
        self.assertEqual(by_key['sodium']['status'], 'below_limit')   # 다른 성분은 그대로 비교한다

    def test_without_body_profile_energy_and_protein_have_no_reference(self):
        _, by_key = cards('today', [full('2026-11-18', '점심', energy=600, protein=20, fiber=30, sodium=900)], estimate=None)
        self.assertEqual(by_key['energy']['status'], 'no_reference')
        self.assertEqual(by_key['protein']['status'], 'no_reference')
        self.assertEqual(by_key['fiber']['status'], 'reached')        # WHO 기준은 신체 정보 없이도 비교


class WeekCardTests(unittest.TestCase):
    def test_every_day_recorded_compares_recorded_day_average(self):
        records = [full('2026-11-16', '점심', energy=500, protein=30, fiber=10, sodium=900),
                   full('2026-11-17', '점심', energy=500, protein=30, fiber=10, sodium=1900),
                   full('2026-11-18', '점심', energy=500, protein=30, fiber=10, sodium=2100)]
        result, by_key = cards('week', records)
        self.assertEqual((result['start'], result['end'], result['days_in_period'], result['recorded_days']), ('2026-11-16', '2026-11-18', 3, 3))
        self.assertEqual(by_key['sodium']['period_total'], 4900)
        self.assertEqual((by_key['sodium']['percent'], by_key['sodium']['status']), (82, 'below_limit'))   # 평균 1,633.3 / 2,000
        self.assertEqual((by_key['protein']['percent'], by_key['protein']['status']), (54, 'low'))          # 30/56

    def test_unrecorded_day_holds_judgement(self):
        records = [full('2026-11-16', '점심', energy=500, protein=30, fiber=10, sodium=900),
                   full('2026-11-18', '점심', energy=500, protein=30, fiber=10, sodium=900)]
        result, by_key = cards('week', records)
        self.assertEqual((result['days_in_period'], result['recorded_days']), (3, 2))
        for card in by_key.values():
            with self.subTest(key=card['key']):
                self.assertEqual(card['status'], 'hold_unrecorded_days')
                self.assertIsNone(card['percent'])
        self.assertEqual(by_key['sodium']['period_total'], 1800)   # 합계는 그대로 보여준다


class NextMealCardTests(unittest.TestCase):
    def test_tips_follow_today_cards_and_reuse_weekly_guidance_wording(self):
        result, _ = cards('next_meal', [full('2026-11-18', '점심', energy=600, protein=20, fiber=30, sodium=2100)])
        self.assertEqual([tip['key'] for tip in result['tips']], ['sodium', 'protein'])
        self.assertIn('국물·소스', result['tips'][0]['action'])
        self.assertEqual(result['note'], NEXT_MEAL_NOTE)

    def test_no_record_asks_to_record_first_and_missing_is_held(self):
        empty, _ = cards('next_meal', [])
        self.assertEqual([tip['key'] for tip in empty['tips']], ['record_first'])
        held, _ = cards('next_meal', [full('2026-11-18', '점심', energy=600, protein=60, fiber=None, sodium=900)])
        self.assertEqual([tip['key'] for tip in held['tips']], ['hold', 'variety'])


class WordingTests(unittest.TestCase):
    def test_never_says_deficient(self):
        # 개발자 결정(2026-12-07): '부족'·'과다'라고 단정하지 않는다.
        for text in [*MESSAGES.values(), NEXT_MEAL_NOTE]:
            with self.subTest(text=text):
                self.assertNotIn('부족', text)
                self.assertNotIn('과다', text)


if __name__ == '__main__':
    unittest.main()
