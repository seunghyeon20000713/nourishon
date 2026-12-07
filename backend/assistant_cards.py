"""건강 비서 빠른 질문 3가지(오늘 요약 / 이번 주 / 다음 끼니)의 '결과 카드'.

숫자는 모두 기존 도구(ToolBox → period_summary·estimate_profile)가 계산한다. 여기서 새로 하는 계산은
'참고값 대비 %' 하나뿐이고, 그것도 AI가 아니라 이 코드가 한다.

비교 규칙(2026-12-07 개발자 결정: '부족'이라고 단정하지 않는다)
- 기준이 확실한 4가지만 비교한다: 열량(유지 에너지 추정), 단백질(내 정보 참고값),
  식이섬유(WHO 25g 이상), 나트륨(WHO 2,000mg 미만).
- 정보가 빠진 음식이 있거나, 이번 주 중 기록하지 않은 날이 있으면 비교하지 않는다(판단 보류).
- 문구는 '낮게/높게 기록됐어요'. '부족·과다'라고 쓰지 않는다.
"""
from collections.abc import Callable
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from backend.assistant_tools import SOURCES
from backend.weekly_guidance import PROTEIN_ACTION, SODIUM_ACTION, VARIETY_ACTION

# 도구 실행 함수: ToolBox.run 또는 호출 기록을 남기는 감싼 함수(가짜 AI의 '계산 근거'에 쓰인다).
Run = Callable[[str, dict], dict]

# (성분, 참고값 종류). at_least: 이상 권장, under: 미만 권장, estimate: 추정값과 비교만.
CARD_NUTRIENTS = (('energy', 'estimate'), ('protein', 'at_least'), ('fiber', 'at_least'), ('sodium', 'under'))
FIBER_REFERENCE_G = 25
SODIUM_REFERENCE_MG = 2000

MESSAGES = {
    'no_records': '기록이 없어요.',
    'hold_missing': '정보가 빠진 음식이 있어 판단하기 어려워요.',
    'hold_unrecorded_days': '기록하지 않은 날이 있어 판단하기 어려워요.',
    'no_reference': '신체 정보가 없어 참고값을 계산하지 않았어요.',
    'low': '참고값보다 낮게 기록됐어요.',
    'reached': '참고값 이상으로 기록됐어요.',
    'high': '참고값보다 높게 기록됐어요.',
    'below_limit': '참고값 미만으로 기록됐어요.',
    'estimate': '유지 에너지 추정과 비교한 값이에요. 먹어야 할 양이 아니에요.',
}
NEXT_MEAL_NOTE = '개별 음식 추천이 아니라 일반적인 식품 구성 안내예요. 알레르기·질환이 있으면 전문가와 상담하세요.'
RECORD_FIRST = '오늘 식사를 먼저 기록하면 다음 끼니를 함께 살펴볼 수 있어요.'
HOLD_TIP = '정보가 빠진 기록이 있어 성분별로 판단하지 않았어요. 일반적인 구성만 안내해요.'


def percent(value: float, reference: float) -> int:
    """참고값 대비 %(정수, 0.5 올림). 화면·가짜 AI와 같은 반올림 규칙."""
    return int(Decimal(str(value * 100 / reference)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def references(reference: dict) -> dict:
    """get_my_reference 결과 → 성분별 (참고값, 출처). 신체 정보가 없으면 열량·단백질은 None."""
    available = reference.get('available')
    return {
        'energy': (reference.get('maintenance_kcal_estimate') if available else None, '내 정보로 계산한 유지 에너지 추정'),
        'protein': (reference.get('protein_reference_g') if available else None, SOURCES['kdri']),
        'fiber': (FIBER_REFERENCE_G, 'WHO Healthy diet'),
        'sodium': (SODIUM_REFERENCE_MG, 'WHO Healthy diet'),
    }


def nutrient_card(key: str, kind: str, total: dict, value, ref: tuple, hold: str | None) -> dict:
    """성분 하나의 카드. value는 비교에 쓰는 하루 값(오늘 합계 또는 기록일 평균)."""
    reference, source = ref
    card = {'key': key, 'label': total['label'], 'value': value, 'unit': total['unit'],
            'missing_count': total['missing_count'], 'reference': reference, 'reference_type': kind,
            'percent': None, 'status': None, 'message': None, 'source': source}
    if hold:
        card['status'] = hold
    elif value is None:
        card['status'] = 'hold_missing'
    elif reference is None:
        card['status'] = 'no_reference'
    else:
        card['percent'] = percent(value, reference)
        if kind == 'estimate':
            card['status'] = 'estimate'
        elif kind == 'at_least':
            card['status'] = 'reached' if value >= reference else 'low'
        else:
            card['status'] = 'high' if value >= reference else 'below_limit'
    card['message'] = MESSAGES[card['status']]
    return card


def today_cards(run: Run, today: date) -> dict:
    day = run('get_day_meals', {'date': today.isoformat()})
    refs = references(run('get_my_reference', {}))
    cards = []
    for key, kind in CARD_NUTRIENTS:
        total = day['totals'][key]
        hold = 'no_records' if not day['recorded'] else 'hold_missing' if total['missing_count'] else None
        cards.append(nutrient_card(key, kind, total, total['value'], refs[key], hold))
    return {'intent': 'today', 'basis_date': today.isoformat(), 'start': today.isoformat(), 'end': today.isoformat(),
            'days_in_period': 1, 'recorded_days': 1 if day['recorded'] else 0, 'meal_count': day['meal_count'],
            'cards': cards, 'tips': [], 'note': day['note']}


def week_cards(run: Run, today: date) -> dict:
    start = today - timedelta(days=today.weekday())   # 월요일~오늘 (가짜 AI의 '이번 주'와 같다)
    data = run('get_period_nutrition', {'start': start.isoformat(), 'end': today.isoformat()})
    refs = references(run('get_my_reference', {}))
    cards = []
    for key, kind in CARD_NUTRIENTS:
        total = data['totals'][key]
        if not data['recorded_days']:
            hold = 'no_records'
        elif total['missing_count']:
            hold = 'hold_missing'
        elif data['recorded_days'] < data['days_in_period']:
            hold = 'hold_unrecorded_days'
        else:
            hold = None
        # 하루 참고값과 비교하려면 하루 값이 필요하다 → 기록일 평균(모든 날 기록·누락 0일 때만 비교에 쓰인다).
        card = nutrient_card(key, kind, total, data['recorded_day_averages'][key]['value'], refs[key], hold)
        card['period_total'] = total['value']
        cards.append(card)
    return {'intent': 'week', 'basis_date': today.isoformat(), 'start': data['start'], 'end': data['end'],
            'days_in_period': data['days_in_period'], 'recorded_days': data['recorded_days'], 'meal_count': data['meal_count'],
            'cards': cards, 'tips': [], 'note': data['note']}


def next_meal_cards(run: Run, today: date) -> dict:
    """오늘 카드를 바탕으로 주간 안내(weekly_guidance)와 같은 일반 실천 문구를 고른다. 특정 음식을 고르지 않는다."""
    result = today_cards(run, today)
    status = {card['key']: card['status'] for card in result['cards']}
    tips = []
    if not result['recorded_days']:
        tips.append({'key': 'record_first', 'action': RECORD_FIRST})
    else:
        if status['sodium'] == 'high':
            tips.append({'key': 'sodium', 'action': SODIUM_ACTION})
        if status['protein'] == 'low':
            tips.append({'key': 'protein', 'action': PROTEIN_ACTION})
        if any(value == 'hold_missing' for value in status.values()):
            tips.append({'key': 'hold', 'action': HOLD_TIP})
        if not any(tip['key'] in ('sodium', 'protein') for tip in tips):
            tips.append({'key': 'variety', 'action': VARIETY_ACTION})
    result.update(intent='next_meal', tips=tips, note=NEXT_MEAL_NOTE)
    return result


BUILDERS = {'today': today_cards, 'week': week_cards, 'next_meal': next_meal_cards}


def build_cards(intent: str, run: Run, today: date) -> dict:
    return BUILDERS[intent](run, today)
