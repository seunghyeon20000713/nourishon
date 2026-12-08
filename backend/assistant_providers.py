"""AI 제공자(가짜 / Gemini). 설정 하나(NOURISHON_AI_PROVIDER)로 바꾼다.

모든 제공자는 같은 약속을 지킨다: 질문을 받아 도구를 부르고(실행은 서버 ToolBox), 결과를 설명하는 문장을 돌려준다.
- FakeProvider: 외부 전송 없이 규칙(키워드·날짜 표현)으로 도구를 고르고 정해진 문장 틀로 설명한다. 비용 0원.
  Gemini가 실패하면 이 제공자로 자동 전환한다.
- GeminiProvider: Google Gemini API의 함수 호출(function calling). 보내는 것은 질문과 도구 결과(숫자·날짜·라벨)뿐이다.
"""
import json
import re
from decimal import ROUND_HALF_UP, Decimal
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date, timedelta

from backend.assistant_cards import build_cards
from backend.assistant_tools import SOURCES, TOOL_SPECS, ToolBox, ToolError

# 2026-12-08 10문항 평가(docs/ai-assistant-eval-2026-12-07.md)에서 찾은 버릇을 규칙 6~10으로 보완했다.
SYSTEM_PROMPT = """너는 NourishOn의 식생활 기록 도우미다. 한국어로 3~5문장으로 답한다.
규칙:
1. 숫자는 직접 계산하지 말고 반드시 도구를 불러 받은 값만 쓴다. 도구 결과에 없는 숫자를 만들지 않는다.
2. 기록된 값만 설명한다. 누락(missing_count)이나 기록하지 않은 날이 있으면 먼저 말하고, 그 경우 충분·부족을 판단하지 않는다.
3. 진단·처방·치료 효과·약·질환에 대한 판단은 하지 않는다. 증상이나 질환 이야기가 나오면 전문가 상담을 권한다.
4. 참고값과 비교할 때는 아래 출처를 정확히 짝지어 밝힌다. 다른 출처를 붙이지 않는다.
   유지 에너지 추정=북미 DRI 에너지 추정식, 단백질 참고값=HealthLink BC(체중 1kg당 0.8g), 나트륨 2,000mg 미만·식이섬유 25g 이상=WHO,
   탄수화물·단백질·지방 비율 범위=2025 한국인 영양소 섭취기준, 운동 소모량=2024 Adult Compendium.
   '진단·처방이 아니다' 같은 면책 문구는 서버가 답변 아래에 따로 붙이므로 답변에 쓰지 않는다.
5. 날짜: 오늘은 {today}({weekday}요일)이다. '오늘'={today}, '어제'={yesterday}, '이번 주'={week_start}~{today}(월요일부터),
   '최근 일주일·최근 7일·요즘'={last7_start}~{today}. 날짜를 직접 계산하지 말고 이 값을 도구 입력으로 쓴다.
6. 사용자의 기록·식사·운동에 대해 말하기 전에 반드시 알맞은 도구를 먼저 부른다. 조회하지 않은 기록을 짐작해서 말하지 않는다.
   '다음 끼니·뭐 먹을까' 질문은 get_day_meals(오늘)과 get_my_reference를 먼저 부른 뒤, 특정 음식 대신 일반적인 식품 구성을 안내한다.
7. 기간은 도구 결과의 start~end 날짜를 그대로 말한다. 최근 7일을 '이번 주'라고 부르지 않는다.
8. 누락(missing_count)은 그 성분 정보가 빠진 '음식 수'다. 날짜 수가 아니다. '식이섬유 정보가 없는 음식이 2개 있어요'처럼 말하고,
   '2일 누락'이라고 말하지 않는다. 기록하지 않은 날은 recorded_days·days_in_period로만 말한다.
   누락은 그 성분에만 해당하므로, 다른 성분을 설명할 때 관계없는 성분의 누락을 이유로 들지 않는다.
9. 숫자 표시: kcal·mg는 정수, g·%는 소수 첫째 자리까지, 천 단위 쉼표(예: 2,131kcal, 30.3g).
10. 사용자가 먼저 말하지 않은 질환 이름·약·영양제를 꺼내지 않는다.
11. '부족·결핍·과다'라고 단정하지 않는다. 참고값과 다르면 '참고값보다 낮게(높게) 기록됐어요'라고 말한다.
12. 평균을 말할 때는 '7일 중 5일 기록'처럼 기록한 날 수를 함께 말한다.
13. '진단·처방·치료'라는 낱말을 쓰지 않는다. 필요하면 '자세한 상담은 의사·임상영양사와 하세요'라고만 말한다."""

WEEKDAYS = '월화수목금토일'


def system_prompt(today: date) -> str:
    """날짜 계산은 AI에게 맡기지 않고 코드가 미리 해서 넣는다(평가 Q4·Q7의 기간 혼동 방지)."""
    return SYSTEM_PROMPT.format(today=today.isoformat(), weekday=WEEKDAYS[today.weekday()],
                                yesterday=(today - timedelta(days=1)).isoformat(),
                                week_start=(today - timedelta(days=today.weekday())).isoformat(),
                                last7_start=(today - timedelta(days=6)).isoformat())

class ProviderError(RuntimeError):
    """제공자 호출 실패(키 없음·사용량 초과·네트워크·형식 오류). 메시지에 키나 질문 원문을 넣지 않는다."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Reply:
    text: str
    provider: str
    tool_calls: list = field(default_factory=list)
    cards: dict | None = None   # 빠른 질문 3가지일 때 가짜 AI가 만든 결과 카드(assistant_cards.py)


def fmt(value, unit: str) -> str:
    """화면 nutrientFormat.ts와 같은 표시 규칙: kcal·mg 정수, g 소수 첫째 자리."""
    if value is None:
        return '정보 없음'
    digits = 0 if unit in ('kcal', 'mg') else 1
    # 화면(Intl.NumberFormat)과 같은 '반올림(0.5 올림)'. 파이썬 기본 round는 짝수 쪽으로 반올림해 41.25 → 41.2가 된다.
    rounded = Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    if value > 0 and rounded == 0:
        return f"{'1' if digits == 0 else '0.1'} 미만 {unit}"
    text = f'{rounded:,.{digits}f}'
    if digits and text.endswith('.0'):
        text = text[:-2]
    return f'{text} {unit}'


# ---------------------------------------------------------------- 가짜 AI(규칙 기반)
KEYWORDS = [('sodium', ('나트륨', '소금', '짜게', '짠')), ('protein', ('단백질',)), ('fiber', ('식이섬유', '섬유')),
            ('sugar', ('당류', '설탕', '단 거')), ('fat', ('지방',)), ('carbohydrate', ('탄수화물', '탄수')),
            ('activity', ('운동', '걷기', '등산', '활동')), ('energy', ('열량', '칼로리', 'kcal', '얼마나 먹'))]


def resolve_period(question: str, today: date) -> tuple[date, date, str]:
    if '어제' in question:
        day = today - timedelta(days=1)
        return day, day, '어제'
    if '그제' in question or '그저께' in question:
        day = today - timedelta(days=2)
        return day, day, '그저께'
    if '지난주' in question or '지난 주' in question:
        start = today - timedelta(days=today.weekday() + 7)
        return start, start + timedelta(days=6), '지난주'
    if '이번 달' in question or '이번달' in question:
        return today.replace(day=1), today, '이번 달'
    if '최근' in question or '요즘' in question or '일주일' in question or '7일' in question:   # '요즘'은 평가 Q8에서 추가
        return today - timedelta(days=6), today, '최근 7일'
    if '오늘' in question:
        return today, today, '오늘'
    return today - timedelta(days=today.weekday()), today, '이번 주'


# 빠른 질문 3가지(오늘 요약 / 이번 주 살펴보기 / 다음 끼니). 띄어쓰기를 지운 뒤 찾는다('이번주'='이번 주').
NEXT_MEAL_WORDS = ('뭐먹을까', '뭘먹을까', '뭐먹지', '뭘먹지', '뭐먹으면', '뭘먹으면', '다음끼니', '다음식사', '메뉴추천', '식단추천', '먹을거추천')
WEEK_WORDS = ('이번주', '부족', '모자라', '모자랐')
OTHER_PERIOD_WORDS = ('어제', '그제', '그저께', '지난주', '이번달', '최근', '요즘', '일주일', '7일')


def classify_intent(question: str) -> str | None:
    """질문이 빠른 질문 3가지 중 무엇인지 규칙으로 고른다. 해당 없으면 None.

    순서가 중요하다: '오늘 저녁 뭐 먹을까'는 '오늘'이 있어도 다음 끼니 질문이다.
    다른 기간(어제·지난주 등)이 붙은 질문은 기존 기간 질문 규칙(resolve_period)에 맡긴다.
    """
    text = re.sub(r'\s+', '', question)
    if any(word in text for word in NEXT_MEAL_WORDS):
        return 'next_meal'
    if any(word in text for word in OTHER_PERIOD_WORDS):
        return None
    if '오늘' in text:
        return 'today'
    if any(word in text for word in WEEK_WORDS):
        return 'week'
    return None


OUT_OF_SCOPE = ('지금은 오늘 요약, 이번 주 살펴보기, 다음 끼니 안내와 기록된 영양소·운동 질문만 도와드릴 수 있어요. '
                '예: "오늘 나 어떻게 먹었어?", "이번 주 나트륨 어때?", "저녁 뭐 먹을까?"')
HOLD_REASONS = {'hold_missing': '정보 누락', 'hold_unrecorded_days': '기록 안 한 날 있음', 'no_reference': '참고값 없음'}


def describe_cards(result: dict) -> str:
    """결과 카드를 정해진 문장 틀로 설명한다(가짜 AI). '부족'이라고 단정하지 않는다."""
    if result['intent'] == 'next_meal':
        return ' '.join(tip['action'] for tip in result['tips']) + ' ' + result['note']
    label = '오늘' if result['intent'] == 'today' else '이번 주'
    span = f"{label}({result['start']})" if result['start'] == result['end'] else f"{label}({result['start']}~{result['end']})"
    if not result['recorded_days']:
        return f'{span}에는 식사 기록이 없어요. 기록하지 않은 날은 0으로 계산하지 않아서 판단할 수 없어요.'
    text = f"{span} {result['days_in_period']}일 중 {result['recorded_days']}일, 식사 {result['meal_count']}건 기록 기준이에요. "
    groups = {'low': [], 'high': [], 'hold': []}
    for card in result['cards']:
        if card['status'] == 'low':
            groups['low'].append(card['label'])
        elif card['status'] == 'high':
            groups['high'].append(card['label'])
        elif card['status'] in HOLD_REASONS:
            groups['hold'].append(f"{card['label']}({HOLD_REASONS[card['status']]})")
    if groups['low']:
        text += f"참고값보다 낮게 기록된 것은 {', '.join(groups['low'])}예요. "
    if groups['high']:
        text += f"참고값보다 높게 기록된 것은 {', '.join(groups['high'])}예요. "
    if groups['hold']:
        text += f"{', '.join(groups['hold'])}은 판단하지 않았어요. "
    return text + '숫자와 출처는 카드에서 확인하세요. 기록된 식사만 본 참고 설명이고 진단이나 처방이 아니에요.'


class FakeProvider:
    name = 'fake'

    def answer(self, question: str, tools: ToolBox, today: date) -> Reply:
        calls = []

        def call(name, args):
            result = tools.run(name, args)
            calls.append({'name': name, 'args': args, 'result': result})
            return result

        topic = next((key for key, words in KEYWORDS if any(word in question for word in words)), None)
        if topic is None:
            # 영양소·운동 이름이 없으면 빠른 질문 3가지인지 본다. 날짜만 있는 질문('어제 어땠어?')은 예전처럼 열량으로 답한다.
            intent = classify_intent(question)
            if intent:
                cards = build_cards(intent, call, today)
                return Reply(describe_cards(cards), self.name, calls, cards)
            if not any(word in re.sub(r'\s+', '', question) for word in OTHER_PERIOD_WORDS):
                return Reply(OUT_OF_SCOPE, self.name, calls)
            topic = 'energy'
        start, end, label = resolve_period(question, today)

        period = {'start': start.isoformat(), 'end': end.isoformat()}
        span = f'{label}({start})' if start == end else f'{label}({start}~{end})'
        if topic == 'activity':
            data = call('get_activity_summary', period)
            if not data['record_count']:
                text = f'{span}에는 운동 기록이 없어요. 기록하지 않은 날을 운동 0분으로 보지는 않아요.'
            else:
                text = (f"{span} {data['days_in_period']}일 중 {data['active_days']}일, 운동 {data['record_count']}건을 기록했어요. "
                        f"총 {fmt(data['total_minutes'], '분').replace(' 분', '분')}, 표준 MET 기준 추정 {fmt(data['gross_kcal_estimate'], 'kcal')}예요. "
                        '개인 실측값이 아니며, 식사 열량에서 자동으로 빼지 않아요.')
            return Reply(text, self.name, calls)

        data = call('get_period_nutrition', period)
        nutrient = data['totals'][topic]
        average = data['recorded_day_averages'][topic]
        days = f"{span} {data['days_in_period']}일 중 {data['recorded_days']}일 기록"
        if not data['recorded_days']:
            text = f'{span}에는 식사 기록이 없어요. 기록하지 않은 날은 0으로 계산하지 않아서 판단할 수 없어요.'
        elif nutrient['value'] is None:
            text = f"{days}했지만 {nutrient['label']} 정보가 있는 음식이 없어요(정보가 빠진 음식 {nutrient['missing_count']}개). 정보가 없어서 판단하지 않아요."
        else:
            text = f"{days} 기준, 확인된 {nutrient['label']} 합계는 {fmt(nutrient['value'], nutrient['unit'])}"
            if average['days'] > 1:
                text += f"이고 기록일 평균은 {fmt(average['value'], nutrient['unit'])}({average['days']}일)"
            text += '이에요. '
            if nutrient['missing_count']:
                text += f"다만 이 성분 정보가 빠진 음식이 {nutrient['missing_count']}개 있어 실제보다 적을 수 있어 충분·부족을 판단하지 않아요. "
            reference = call('get_my_reference', {})
            if topic == 'sodium':
                text += 'WHO는 일반 성인 나트륨을 하루 2,000mg 미만으로 권고해요. '
            elif topic == 'protein' and reference.get('available') and reference.get('protein_reference_g'):
                text += f"내 정보 기준 일반 성인 단백질 참고값은 하루 {fmt(reference['protein_reference_g'], 'g')}이에요(HealthLink BC 일반 성인 참고). "
            elif topic == 'fiber':
                text += 'WHO는 일반 성인 식이섬유를 하루 25g 이상으로 권고해요. '
            text += '기록된 식사만 본 참고 설명이고 진단이나 처방이 아니에요.'
        return Reply(text, self.name, calls)


# ---------------------------------------------------------------- Gemini
GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'


def _post_json(url: str, body: dict, headers: dict, timeout: float) -> dict:
    request = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode(), headers=headers, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
        raise ProviderError('quota' if status == 429 else f'http_{status}') from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ProviderError('network') from None
    except (ValueError, UnicodeDecodeError):
        raise ProviderError('bad_response') from None


class GeminiProvider:
    name = 'gemini'

    def __init__(self, api_key: str, model: str, post=_post_json, timeout: float = 20.0, max_rounds: int = 3):
        if not api_key:
            raise ProviderError('missing_key')
        self.api_key, self.model, self.post, self.timeout, self.max_rounds = api_key, model, post, timeout, max_rounds

    def request_body(self, contents: list, today: date) -> dict:
        return {'systemInstruction': {'parts': [{'text': system_prompt(today)}]},
                'contents': contents,
                'tools': [{'functionDeclarations': TOOL_SPECS}],
                'generationConfig': {'temperature': 0.2, 'maxOutputTokens': 600}}

    def answer(self, question: str, tools: ToolBox, today: date) -> Reply:
        contents = [{'role': 'user', 'parts': [{'text': question}]}]
        calls = []
        url = GEMINI_URL.format(model=self.model)
        # API 키는 URL이 아니라 헤더로 보낸다(로그·오류 메시지에 남지 않게).
        headers = {'Content-Type': 'application/json', 'x-goog-api-key': self.api_key}
        for _ in range(self.max_rounds + 1):
            data = self.post(url, self.request_body(contents, today), headers, self.timeout)
            try:
                content = data['candidates'][0]['content']
                parts = content['parts']
            except (KeyError, IndexError, TypeError):
                raise ProviderError('bad_response') from None
            function_calls = [part['functionCall'] for part in parts if isinstance(part, dict) and 'functionCall' in part]
            if not function_calls:
                text = ''.join(part.get('text', '') for part in parts if isinstance(part, dict)).strip()
                if not text:
                    raise ProviderError('empty')
                return Reply(text, self.name, calls)
            if len(calls) + len(function_calls) > 6:
                raise ProviderError('too_many_calls')
            # Gemini 3은 함수 호출 부분에 thoughtSignature를 붙인다. 받은 모델 응답을 그대로 다시 보내야 4xx 오류가 나지 않는다(공식 문서).
            contents.append({'role': 'model', 'parts': parts})
            responses = []
            for call in function_calls:
                name, args = call.get('name'), call.get('args') or {}
                try:
                    result = tools.run(name, args)
                except ToolError as error:
                    result = {'error': str(error)}
                calls.append({'name': name, 'args': args, 'result': result})
                response = {'name': name, 'response': result}
                if call.get('id'):
                    response['id'] = call['id']   # Gemini 3은 호출마다 id를 주고, 결과에 같은 id를 요구한다
                responses.append({'functionResponse': response})
            contents.append({'role': 'user', 'parts': responses})
        raise ProviderError('too_many_rounds')


def build_provider(kind: str, api_key: str | None, model: str):
    if kind == 'gemini':
        return GeminiProvider(api_key or '', model)
    return FakeProvider()


# ---------------------------------------------------------------- 숫자 보호
_NUMBER = re.compile(r'\d[\d,]*(?:\.\d+)?')


def _numbers(value, found: set):
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        for digits in (0, 1, 2):
            found.add(round(float(value), digits))
        return
    if isinstance(value, str):
        for match in _NUMBER.findall(value):
            found.add(float(match.replace(',', '')))
        return
    if isinstance(value, dict):
        for item in value.values():
            _numbers(item, found)
    if isinstance(value, list):
        for item in value:
            _numbers(item, found)


def unknown_numbers(text: str, question: str, calls: list, today: date) -> list[str]:
    """AI 문장의 숫자 중 도구 결과·질문·날짜·고정 기준값에 없는 것을 찾는다(지어낸 숫자 차단)."""
    allowed = {2000.0, 25.0, 0.0, float(today.year), float(today.month), float(today.day)}
    _numbers(list(SOURCES.values()), allowed)   # 출처 이름 속 연도·기준값(2025·2024·0.8 등). 평가 Q3에서 '2025'가 잘못 걸렸다
    _numbers(question, allowed)
    for call in calls:
        _numbers(call['args'], allowed)
        _numbers(call['result'], allowed)
        for value in re.findall(r'\d{4}-\d{2}-\d{2}', json.dumps(call['result'])):
            year, month, day = value.split('-')
            allowed |= {float(year), float(month), float(day)}
    bad = []
    for match in _NUMBER.findall(text):
        number = float(match.replace(',', ''))
        if not any(abs(number - ok) < 1e-9 for ok in allowed):
            bad.append(match)
    return bad


# ---------------------------------------------------------------- 의료 표현 보호
# 질문 쪽은 assistant.REFUSE_PATTERNS가 막는다. 여기서는 AI가 쓴 '답변 문장'을 검사한다.
# 1) 먼저 안전한 문장(부정·상담 권유)을 지운다: "진단이나 처방이 아니에요", "치료 중이라면 전문가와 상담하세요".
# 2) 남은 문장에 질환·약·치료 효과 표현이 있으면 걸린다. 의심스러우면 막는다(잘못 막으면 기본 설명으로 바뀔 뿐이다).
_SAFE_MEDICAL = re.compile(
    r'(진단|처방|치료)[^.!?\n]{0,15}(아[니닌닙님]|않|대신하지|대신할 수 없|도와드릴 수 없)'   # 아니·아닌·아닙니다·아님(2026-12-08 평가에서 보완)
    r'|(증상|질환|치료 ?중|질병)[^.!?\n]{0,40}(상담|전문가)'
    r'|(진단|처방)[^.!?\n]{0,25}(의사|임상영양사|전문가)[^.!?\n]{0,15}(상담|받|문의)')   # '진단·처방은 의사와 상담하세요'
_MEDICAL_CLAIM = re.compile(
    r'진단|처방|치료|완치|낫게|나아질|좋아질|예방|개선 ?효과|복용|약물|약을|먹는 ?약|영양제|보충제|'
    r'당뇨|혈당|고혈압|혈압|고지혈|콜레스테롤|질환|질병|암\b|암을|암이|갑상선|신장|간 ?수치')


def medical_claims(text: str) -> list[str]:
    """답변 문장에서 진단·처방·약·질환·치료 효과 표현을 찾는다. 안전한 부정·상담 권유 문장은 제외."""
    return _MEDICAL_CLAIM.findall(_SAFE_MEDICAL.sub(' ', text))
