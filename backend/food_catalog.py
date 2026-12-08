"""정제 JSON을 순차적으로 읽어 임시 SQLite 조회 파일을 만든다. 개인 기록 DB와 무관하다."""
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from itertools import tee
from pathlib import Path

from backend.food_search import duplicate_key, food_summary, match_key, query_terms, segment_key
from backend.food_comparison import compare_foods
from backend.meal import calculate_meal


def iter_food_rows(path: Path):
    """최상위 JSON 배열을 한 행씩 읽는다. 잘린 배열·후행 문자·잘못된 구분자를 거부한다."""
    decoder = json.JSONDecoder()
    with path.open(encoding='utf-8') as source:
        buffer, eof = '', False

        def more():
            nonlocal buffer, eof
            chunk = source.read(65536)
            buffer += chunk
            eof = not chunk

        def trim():
            nonlocal buffer
            buffer = buffer.lstrip()
            while not buffer and not eof:
                more()
                buffer = buffer.lstrip()

        trim()
        if not buffer.startswith('['):
            raise ValueError('식품 배열이 필요합니다.')
        buffer = buffer[1:]
        trim()
        if buffer.startswith(']'):
            buffer = buffer[1:]
        else:
            while True:
                trim()
                while True:
                    try:
                        row, end = decoder.raw_decode(buffer)
                        break
                    except json.JSONDecodeError:
                        if eof:
                            raise ValueError('식품 JSON이 완전하지 않습니다.') from None
                        more()
                if not isinstance(row, dict):
                    raise ValueError('식품 행은 객체여야 합니다.')
                buffer = buffer[end:]
                yield row
                trim()
                if buffer.startswith(']'):
                    buffer = buffer[1:]
                    break
                if not buffer.startswith(','):
                    raise ValueError('식품 행 구분자가 잘못됐습니다.')
                buffer = buffer[1:]
        trim()
        if buffer:
            raise ValueError('식품 배열 뒤에 다른 내용이 있습니다.')


class DiskFoodCatalog:
    """원본 순서·문자열 정규화·계산 함수를 보존하며 요청 단위로 행을 읽는다."""
    def __init__(self, path: Path, expected_count: int):
        self._temporary = tempfile.TemporaryDirectory(prefix='nourishon-food-')
        self.path = Path(self._temporary.name)/'catalog.sqlite3'
        self.count = 0
        try:
            with closing(sqlite3.connect(self.path)) as connection:
                connection.execute('PRAGMA cache_size=-2048')
                # 2026-12-08 검색 속도: 검색할 때 훑는 칸(이름·순서용 값)만 작은 표 food_index에 따로 둔다.
                # 예전에는 원본 JSON(payload)과 긴 중복 키가 같은 표에 있어 검색 한 번에 약 300MB 파일 전체를 읽었다.
                # 원본 JSON은 foods 표에서 화면에 보여 줄 몇 줄만 위치(position)로 꺼낸다.
                connection.execute('CREATE TABLE foods (position INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, payload TEXT NOT NULL)')
                connection.execute('CREATE TABLE food_index (position INTEGER PRIMARY KEY, name TEXT NOT NULL, segments TEXT NOT NULL, kind INTEGER NOT NULL, dup INTEGER NOT NULL)')
                with connection:
                    for index, row in enumerate(iter_food_rows(path), 1):
                        code = row['FOOD_CD']
                        if not isinstance(code, str) or not code or row['NUT_CON_SRTR_QUA'] != '100g':
                            raise ValueError('식품코드 또는 기준량이 잘못됐습니다.')
                        # 값이 완전히 같은 식품 묶음 번호: 긴 키(수백 글자)의 64비트 지문. 따로 기억할 목록이 없어 메모리를 쓰지 않는다.
                        # 식품 29만 개에서 서로 다른 키가 같은 지문을 가질 확률은 약 10억분의 2다.
                        dup = int.from_bytes(hashlib.blake2b(duplicate_key(row).encode('utf-8'), digest_size=8).digest(), 'big', signed=True)
                        connection.execute('INSERT INTO foods VALUES (?,?,?)', (index, code, json.dumps(row, ensure_ascii=False, allow_nan=False)))
                        # name은 띄어쓰기·구분자를 뺀 비교용 키, kind는 음식(D)0·원재료(R)1·가공식품2 (backend.food_search.search_rank와 같은 규칙)
                        connection.execute('INSERT INTO food_index VALUES (?,?,?,?,?)',
                                           (index, match_key(row['FOOD_NM']), segment_key(row['FOOD_NM']), {'D':0,'R':1}.get(code[:1],2), dup))
                        self.count = index
                if not self.count or self.count != expected_count:
                    raise ValueError('식품 개수가 완료 보고서와 다릅니다.')
        except BaseException:
            self.close()
            raise

    def close(self):
        self._temporary.cleanup()

    def _connect(self):
        connection = sqlite3.connect(self.path)
        connection.execute('PRAGMA query_only=ON')
        connection.execute('PRAGMA cache_size=-2048')
        return connection

    @staticmethod
    def _terms(query):
        terms = query_terms(query)
        if not terms:
            raise ValueError('검색어를 입력해주세요.')
        # 검색어는 최대 100자라 단어 수도 제한된다. SQL에는 단어 수만큼 ? 자리만 만들고 값은 항상 바인딩한다.
        return terms[:20]

    @staticmethod
    def _where(terms, column='name'):
        return ' AND '.join([f'instr({column},?)>0'] * len(terms))

    def search(self, query: str, offset: int, limit: int) -> dict:
        terms = self._terms(query)
        joined = ''.join(terms)
        where = self._where(terms)
        with closing(self._connect()) as connection:
            # 값이 완전히 같은 식품(dup)은 한 줄로 센다. 대표는 원본 순서가 가장 빠른 것.
            total = connection.execute(f'SELECT count(DISTINCT dup) FROM food_index WHERE {where}', terms).fetchone()[0]
            # 순서: 이름이 같음 → 검색어로 시작 → 밑줄 뒤 부분이 검색어로 시작 → 포함, 같은 단계는 음식→원재료→가공식품, 짧은 이름, 원본 순서
            # 정렬은 작은 표에서만 하고(원본 JSON을 정렬에 싣지 않음), 고른 몇 줄만 원본을 꺼낸다.
            page = connection.execute(
                f'SELECT g.p, g.n FROM (SELECT MIN(position) AS p, COUNT(*) AS n FROM food_index WHERE {where} GROUP BY dup) g '
                'JOIN food_index s ON s.position = g.p '
                'ORDER BY CASE WHEN s.name=? THEN 0 WHEN substr(s.name,1,length(?))=? THEN 1 WHEN instr(s.segments,?)>0 THEN 2 ELSE 3 END, s.kind, length(s.name), s.position '
                'LIMIT ? OFFSET ?', (*terms, joined, joined, joined, '|' + joined, limit, offset)).fetchall()
            items = []
            for position, count in page:
                payload = connection.execute('SELECT payload FROM foods WHERE position=?', (position,)).fetchone()[0]
                items.append({**food_summary(json.loads(payload)), 'same_count': count})
        return {'total':total, 'offset':offset, 'limit':limit, 'items':items}

    def compare(self, query: str, focus: str, offset: int, limit: int):
        terms = self._terms(query)
        with closing(self._connect()) as connection:
            # 기존 비교 함수를 재사용해 숫자·결측·동점 순서 규칙을 유지한다.
            cursor = connection.execute(f'SELECT f.payload, s.name FROM food_index s JOIN foods f ON f.position = s.position WHERE {self._where(terms, 's.name')} ORDER BY s.position', terms)
            left, right = tee(cursor)
            result = compare_foods((json.loads(row[0]) for row in left), (row[1] for row in right), query, focus, offset, limit)
            for food in result['items']:
                food['source_row_number'] = connection.execute('SELECT position FROM foods WHERE code=?', (food['food_code'],)).fetchone()[0]
        return result

    def meal(self, entries: list[dict]):
        selected, positions = {}, {}
        with closing(self._connect()) as connection:
            for entry in entries:
                code = entry['food_code']
                if code in selected:
                    continue
                item = connection.execute('SELECT position,payload FROM foods WHERE code=?', (code,)).fetchone()
                if item is None:
                    raise LookupError('해당 식품코드가 없습니다.')
                positions[code], payload = item
                selected[code] = json.loads(payload)
        result = calculate_meal(list(selected.values()), entries)
        for food in result['foods']:
            food['source_row_number'] = positions[food['food_code']]
        return result
