"""로컬 원본 JSON에서 100g 기준 식품을 검색하고 코드로 선택한다."""

import argparse
import json
import re
import unicodedata
from pathlib import Path

from backend.brands import known_brand
from backend.prepare_food_sample import NUTRIENTS


def _normalize_name(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


# 이름 비교용 키: 띄어쓰기·밑줄·쉼표·가운뎃점을 무시한다.
# 원본 이름은 "김치찌개_돼지고기", "귀리, 오트밀"처럼 구분자가 섞여 있어 사용자가 띄어 쓰면 찾지 못했다(2026-11-17).
_IGNORED = str.maketrans("", "", "_,·")


def match_key(value: str) -> str:
    return "".join(unicodedata.normalize("NFKC", value).casefold().translate(_IGNORED).split())


def query_terms(query: str) -> list[str]:
    """검색어를 단어로 나눈다. 모든 단어가 이름에 들어 있어야 일치로 본다."""
    return [term for term in (match_key(word) for word in unicodedata.normalize("NFKC", query).casefold().split()) if term]


def matches_terms(terms: list[str], key: str) -> bool:
    return all(term in key for term in terms)


def segment_key(name: str) -> str:
    """밑줄 뒤 부분의 비교용 키. 예: '도넛_우유 도넛' → '|우유도넛'. 밑줄이 없으면 빈 문자열."""
    parts = name.split("_")[1:]
    return "".join("|" + match_key(part) for part in parts)


# 식품코드 첫 글자로 나눈 종류(식약처 DB 그룹: D 음식, R 원재료성, P 가공식품). search_rank의 순서 규칙과 같다.
FOOD_KINDS = {"D": "dish", "R": "ingredient"}


def food_kind(food_code: str) -> str:
    return FOOD_KINDS.get(food_code[:1], "product")


def _per_100g(raw) -> float | None:
    """100g당 값. 비어 있으면 None(정보 없음)으로 두고 0으로 바꾸지 않는다."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    if type(raw) not in (str, int, float):
        raise TypeError("영양성분은 숫자 또는 숫자 문자열이어야 합니다.")
    return float(raw)


# 화면용 짧은 업체명(2026-12-08 개발자 요청: '씨제이제일제당㈜'은 '씨제이제일제당'만, '(진천공장)' 같은 부가 설명은 빼기).
# 회사 형태·법인 종류·끝의 괄호(공장·지점·나라)만 뗀다. '협동조합'은 이름의 일부(예: 서울우유협동조합)라 남긴다. 원본은 그대로 둔다.
_LEGAL_FORMS = re.compile(
    r"농업회사법인|영농조합법인|어업회사법인|주식회사|유한책임회사|유한회사|합자회사|합명회사|재단법인|사단법인"
    r"|[㈜㈔㈕]|\((?:주|유|재|사|합)\)")
_TRAILING_PAREN = re.compile(r"\s*\([^()]*\)\s*$")
_ENGLISH_FORMS = re.compile(r"[,\s]*\b(?:CO\.?\s*,?\s*LTD|PTE\.?\s*LTD|PVT\.?\s*LTD|LTD|INC|CORP|CORPORATION|LIMITED|LLC|GMBH)\b\.?\s*$", re.I)


def short_company(name: str | None) -> str | None:
    if not name:
        return None
    short = _LEGAL_FORMS.sub(" ", name)
    previous = None
    while previous != short:   # '(주)OO(진천공장)(2)'처럼 끝 괄호가 여러 개일 수 있다
        previous = short
        short = _ENGLISH_FORMS.sub("", _TRAILING_PAREN.sub("", short))
    short = " ".join(short.split()).strip(" ,.")
    return short or name.strip()

def brand_of(row: dict) -> str | None:
    short = short_company(row.get("MAKER_NM"))
    return short if food_kind(row["FOOD_CD"]) == "dish" else known_brand(short)

# 검색 목록에서 '완전히 같은 식품'을 한 줄로 보이기 위한 열(2026-12-08, 신라면 5줄 = 연도·공장별 신고, 값은 모두 같음).
# 화면에 보이거나 계산에 쓰이는 값이 하나라도 다르면 다른 식품으로 둔다. 식품코드·신고일은 비교하지 않는다.
DUPLICATE_FIELDS = ("FOOD_NM", "MAKER_NM", "IMPORTER_NM", "FOOD_CAT1_NM", "FOOD_WEIGHT", "FOOD_WEIGHT_UNIT",
                    "SERVING_AMOUNT", "SERVING_UNIT", *NUTRIENTS)


def duplicate_key(row: dict) -> str:
    return json.dumps([food_kind(row["FOOD_CD"]), *(row.get(key) for key in DUPLICATE_FIELDS)], ensure_ascii=False)

def food_summary(row: dict) -> dict:
    """검색 결과 한 줄. 같은 이름을 구분하도록 종류·분류·100g당 성분을 함께 준다(2026-12-08)."""
    return {"food_code": row["FOOD_CD"], "food_name": row["FOOD_NM"], "basis": "100g",
            "source_name": row["SRC_NM"], "reference_date": row["CRTR_YMD"], "updated_date": row.get("UPDATE_DATE"),
            "kind": food_kind(row["FOOD_CD"]), "category": row.get("FOOD_CAT1_NM") or None,
            "per_100g": {name: _per_100g(row.get(key)) for key, (name, _) in NUTRIENTS.items()},
            # 2단계(2026-12-08): 업체명·수입업체명·식품중량(정제본 20261208부터. 이전 정제본이면 None).
            "maker": short_company(row.get("MAKER_NM")), "importer": short_company(row.get("IMPORTER_NM")),
            # 화면에 보이는 브랜드: 외식 메뉴(D)의 업체명은 가게 이름 그대로, 제품은 알려진 브랜드 목록에 있을 때만(backend/brands.py).
            "brand": brand_of(row),
            "maker_official": row.get("MAKER_NM"),   # 원본 업체명(화면에는 짧은 이름만 쓴다)
            "weight": {"value": row["FOOD_WEIGHT"], "unit": row["FOOD_WEIGHT_UNIT"]} if row.get("FOOD_WEIGHT") else None,
            "serving": {"value": row["SERVING_AMOUNT"], "unit": row["SERVING_UNIT"]} if row.get("SERVING_AMOUNT") else None}


def search_rank(terms: list[str], key: str, food_code: str, segments: str = "") -> tuple[int, int, int]:
    """보여줄 순서: 이름이 같음 → 검색어로 시작 → 밑줄 뒤 부분이 검색어로 시작 → 포함.
    같은 단계는 음식(D) → 원재료(R) → 가공식품(P), 짧은 이름 먼저.
    밑줄 뒤 부분을 '검색어로 시작'과 같은 단계로 두면 '도넛_우유 도넛'이 '우유, 저지방우유'보다 앞서서(실측) 한 단계 뒤에 둔다(2026-11-17)."""
    joined = "".join(terms)
    tier = 0 if key == joined else 1 if key.startswith(joined) else 2 if "|" + joined in segments else 3
    kind = {"dish": 0, "ingredient": 1}.get(food_kind(food_code), 2)
    return tier, kind, len(key)


def search_foods(rows: list[dict], query: str) -> list[dict]:
    """이름 부분 일치로 검색한다. 빈 검색어는 거부하고 원본 순서를 유지한다."""
    if not isinstance(query, str):
        raise TypeError("검색어는 문자열이어야 합니다.")
    terms = query_terms(query)
    if not terms:
        raise ValueError("검색어를 입력해야 합니다.")
    return [dict(row) for row in rows
            if row["NUT_CON_SRTR_QUA"] == "100g"
            and matches_terms(terms, match_key(row["FOOD_NM"]))]


def select_food(rows: list[dict], food_code: str) -> dict:
    """100g 기준 식품을 정확한 코드로 선택한다. 없거나 중복이면 오류 처리한다."""
    if not isinstance(food_code, str):
        raise TypeError("식품코드는 문자열이어야 합니다.")
    code = food_code.strip()
    if not code:
        raise ValueError("식품코드를 입력해야 합니다.")
    matches = [row for row in rows
               if row["NUT_CON_SRTR_QUA"] == "100g" and row["FOOD_CD"] == code]
    if not matches:
        raise LookupError("해당 코드의 100g 기준 식품이 없습니다.")
    if len(matches) > 1:
        raise ValueError("식품코드가 중복되어 하나를 선택할 수 없습니다.")
    return dict(matches[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--query", help="식품명 부분 검색")
    mode.add_argument("--food-code", help="정확한 식품코드 선택")
    args = parser.parse_args()
    try:
        rows = json.loads(args.source.read_text(encoding="utf-8"))
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError("원본은 식품 행의 목록이어야 합니다.")
        matches = (search_foods(rows, args.query) if args.query is not None
                   else [select_food(rows, args.food_code)])
        display = [{key: row[key] for key in (
            "FOOD_CD", "FOOD_NM", "NUT_CON_SRTR_QUA", "SRC_NM", "CRTR_YMD"
        )} for row in matches]
    except (OSError, ValueError, TypeError, LookupError) as error:
        parser.exit(1, f"오류: {error}\n")
    print(json.dumps(display, ensure_ascii=False, indent=2))
    print(f"검색·선택 결과: {len(display)}개")
