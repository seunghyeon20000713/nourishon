"""로컬 음식 계산·회원·개인 기록 API. 외부 공개용 설정은 별도 단계."""

import json
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
import psycopg
from backend.activity_log import ACTIVITIES, ActivityRecord, calculate_activity
from backend.accounts import router as account_router, Measurement
from backend.assistant import router as assistant_router
from backend.database import database_url as read_database_url, connect
from backend.settings import Settings, load_settings
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.food_search import duplicate_key, food_summary, match_key, matches_terms, query_terms, search_rank, segment_key
from backend.food_comparison import compare_foods
from backend.food_catalog import DiskFoodCatalog
from backend.meal import calculate_meal
from backend.profile import ProfileInput, estimate_profile
from backend.nutrition_review import ReviewInput, review_nutrition
from backend.weekly_guidance import WeeklyInput, weekly_guidance


DEFAULT_DATA = (Path(__file__).resolve().parents[1] / "data/processed"
                / "mfds-api-full-normalized-20261208b/foods.json")
FoodCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class MealEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    food_code: FoodCode
    intake_g: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]


class MealRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entries: Annotated[list[MealEntry], Field(min_length=1, max_length=100)]


class FoodWeight(BaseModel):
    value: float
    unit: Literal['g', 'mL']   # mL은 g로 바꾸지 않는다


class FoodSummary(BaseModel):
    food_code: str
    food_name: str
    basis: str
    source_name: str | None
    reference_date: str | None
    updated_date: str | None
    kind: Literal['dish', 'ingredient', 'product']   # 일반 음식 / 원재료 / 가공식품(제품)
    category: str | None
    per_100g: dict[str, float | None]   # 정보 없음은 None(0과 다름)
    same_count: int = 1   # 값이 완전히 같아 한 줄로 합친 식품 수
    maker: str | None = None      # 화면용 짧은 업체명(㈜·농업회사법인·끝 괄호 제거)
    maker_official: str | None = None   # 원본 업체명
    brand: str | None = None   # 화면용 브랜드(외식 가게 이름 또는 알려진 브랜드 목록)
    importer: str | None = None   # 수입업체명(업체명이 없을 때만 의미 있음)
    weight: FoodWeight | None = None
    serving: FoodWeight | None = None   # 1회 섭취참고량(식품 종류별 기준)


class SearchResult(BaseModel):
    total: int
    offset: int
    limit: int
    items: list[FoodSummary]


class FoodCatalog:
    def __init__(self, rows: list[dict]):
        if not isinstance(rows, list) or not rows:
            raise ValueError("비어 있지 않은 식품 목록이 필요합니다.")
        self.rows = rows
        self.by_code = {}
        self.names = []
        self.segments = []
        self.dups = []
        for index, row in enumerate(rows, 1):
            code = row["FOOD_CD"]
            if not code or code in self.by_code or row["NUT_CON_SRTR_QUA"] != "100g":
                raise ValueError("식품코드 또는 기준량이 잘못됐습니다.")
            self.by_code[code] = (index, row)
            self.names.append(match_key(row["FOOD_NM"]))
            self.segments.append(segment_key(row["FOOD_NM"]))
            self.dups.append(duplicate_key(row))

    @property
    def count(self):
        return len(self.rows)

    def compare(self, query, focus, offset, limit):
        return compare_foods(self.rows, self.names, query, focus, offset, limit)

    def search(self, query: str, offset: int, limit: int) -> dict:
        terms = query_terms(query)
        if not terms:
            raise ValueError("검색어를 입력해주세요.")
        # 일치하는 것만 모은 뒤 순위대로 정렬한다(같은 순위는 원본 순서 유지).
        found = sorted((search_rank(terms, name, row["FOOD_CD"], self.segments[index]), index)
                       for index, (row, name) in enumerate(zip(self.rows, self.names))
                       if matches_terms(terms, name))
        # 값이 완전히 같은 식품은 한 줄로(대표 = 가장 앞 순서). 같은 값이면 순위도 같아 정렬 뒤 첫 번째가 대표다.
        groups = {}
        for _, index in found:
            groups.setdefault(self.dups[index], []).append(index)
        unique = list(groups.values())
        items = [{**food_summary(self.rows[group[0]]), "same_count": len(group)} for group in unique[offset:offset + limit]]
        return {"total": len(unique), "offset": offset, "limit": limit, "items": items}

    def meal(self, entries: list[dict]) -> dict:
        selected = {}
        for entry in entries:
            code = entry["food_code"]
            if code not in self.by_code:
                raise LookupError("해당 식품코드가 없습니다.")
            selected[code] = self.by_code[code][1]
        result = calculate_meal(list(selected.values()), entries)
        for food in result["foods"]:
            food["source_row_number"] = self.by_code[food["food_code"]][0]
        return result


def create_app(data_path: Path | None = None, rows: list[dict] | None = None, database_url: str | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    data_path = data_path or settings.food_path or DEFAULT_DATA
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            if rows is None:
                report = json.loads(data_path.with_name("report.json").read_text(encoding="utf-8"))
                if report.get("status") != "completed":
                    raise ValueError
                app.state.catalog = DiskFoodCatalog(data_path, report["output_count"])
            else:
                app.state.catalog = FoodCatalog(rows)
        except (OSError, ValueError, TypeError, LookupError, sqlite3.Error):
            raise RuntimeError("완료된 로컬 정제 데이터가 필요합니다. 전체 정제를 먼저 실행하세요.") from None
        try:
            yield
        finally:
            if isinstance(app.state.catalog, DiskFoodCatalog):
                app.state.catalog.close()
            del app.state.catalog

    app = FastAPI(title="NourishOn 로컬 API", version="0.1.0", lifespan=lifespan,
                  description="로그인 후 개인 기록을 PostgreSQL에 저장합니다.",
                  docs_url=None if settings.mode=='staging' else '/docs',
                  redoc_url=None if settings.mode=='staging' else '/redoc',
                  openapi_url=None if settings.mode=='staging' else '/openapi.json')

    app.state.settings = settings
    app.state.database_url = database_url if database_url is not None else (settings.database_url if settings.mode == 'staging' else (read_database_url() if rows is None else None))
    if settings.mode == 'staging':
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
    app.include_router(account_router)
    app.include_router(assistant_router)

    @app.middleware("http")
    async def private_response(request, call_next):
        path = request.scope['path']
        root = request.scope.get('root_path', '')
        if root and path.startswith(root):
            path = path[len(root):]
        private = path.startswith(("/auth/", "/account/", "/assistant/", "/nutrition/", "/measurements/", "/activities/", "/profile/", "/meals/"))
        if private and request.method in {"POST", "PUT", "PATCH"}:
            chunks, size = [], 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > 2_000_000:
                    return JSONResponse(status_code=413, content={"detail": "한 번에 저장할 기록이 너무 많습니다."}, headers={"Cache-Control":"no-store"})
                chunks.append(chunk)
            request._body = b"".join(chunks)
        response = await call_next(request)
        if private:
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(psycopg.Error)
    async def database_error(request, error):
        return JSONResponse(status_code=503, content={"detail": "DB 연결·저장 상태를 확인하세요. 입력 내용은 오류 응답에 포함하지 않습니다."}, headers={"Cache-Control":"no-store"})

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, error):
        # 기본 검증 오류에 포함될 수 있는 입력 본문을 응답에 복사하지 않는다.
        return JSONResponse(status_code=422, content={"detail": "입력 형식·범위·필수 항목을 확인하세요."})

    @app.get("/ready", summary="식품·DB 스키마 준비 확인")
    def ready():
        try:
            if not app.state.database_url:
                raise ValueError
            with connect(app.state.database_url) as conn:
                versions = {row['version'] for row in conn.execute('SELECT version FROM schema_migrations')}
                if not {1, 2, 3}.issubset(versions):
                    raise ValueError
                conn.execute('SELECT activity_records FROM profiles LIMIT 0')
            return {'status': 'ready'}
        except (psycopg.Error, ValueError):
            return JSONResponse(status_code=503, content={'status':'not_ready'}, headers={'Cache-Control':'no-store'})

    @app.get("/health", summary="서버와 로컬 데이터 상태 확인")
    def health():
        return {"status": "ok", "food_count": app.state.catalog.count, "mode": f"{settings.mode}_authenticated" if app.state.database_url else "local_single_user"}

    @app.get("/foods", response_model=SearchResult, summary="음식명 부분 검색")
    def foods(q: Annotated[str, Query(min_length=1, max_length=100)],
              offset: Annotated[int, Query(ge=0)] = 0,
              limit: Annotated[int, Query(ge=1, le=100)] = 20):
        try:
            return app.state.catalog.search(q, offset, limit)
        except ValueError:
            raise HTTPException(422, "검색어를 입력해주세요.") from None

    @app.get("/foods/compare", summary="검색 결과의 100g당 영양성분 비교")
    def food_comparison(q: Annotated[str, Query(min_length=1, max_length=100)],
                        focus: Literal['protein', 'fiber', 'sodium'] = 'protein',
                        offset: Annotated[int, Query(ge=0, le=10000)] = 0,
                        limit: Annotated[int, Query(ge=1, le=20)] = 8):
        try:
            return app.state.catalog.compare(q, focus, offset, limit)
        except (ValueError, TypeError, OverflowError):
            raise HTTPException(422, "검색어와 식품 정보를 확인하세요.") from None

    @app.post("/meals/calculate", summary="음식별 섭취량으로 한 끼 영양 합계 계산")
    def meal(payload: MealRequest):
        try:
            return app.state.catalog.meal([entry.model_dump() for entry in payload.entries])
        except LookupError:
            raise HTTPException(404, "해당 식품코드가 없습니다.") from None
        except (ValueError, TypeError, OverflowError):
            raise HTTPException(422, "계산할 수 없는 입력입니다.") from None

    @app.get("/activities", summary="표준 MET 운동 목록")
    def activities():
        return {'items': [{'code': code, **item} for code, item in ACTIVITIES.items()]}

    @app.post("/activities/calculate", summary="실제 운동의 MET 소모량 참고 계산")
    def activity_calculation(payload: ActivityRecord):
        return calculate_activity(payload)

    @app.post("/measurements/validate", summary="신체 측정 기록 입력 확인")
    def validate_measurement(payload: Measurement):
        return payload.model_dump(mode="json", exclude_none=True)

    @app.post("/profile/estimate", summary="일반 성인 프로필의 BMI·추정 유지 에너지·참고 기준")
    def profile(payload: ProfileInput):
        try:
            return estimate_profile(payload)
        except ValueError:
            raise HTTPException(422, "프로필 값과 적용 범위를 확인하세요.") from None

    @app.post("/nutrition/weekly-guidance", summary="최근 7일 식사·신체·운동 연결 안내")
    def combined_guidance(payload: WeeklyInput):
        try:
            return weekly_guidance(payload)
        except (ValueError, OverflowError):
            raise HTTPException(422, "기록 범위와 입력 조건을 확인하세요.") from None

    @app.post("/nutrition/review", summary="기록된 식사 스냅샷의 영양 구성과 다음 식사 안내")
    def nutrition_review(payload: ReviewInput):
        try:
            return review_nutrition(payload)
        except (ValueError, OverflowError):
            raise HTTPException(422, "영양 값과 계산 범위를 확인하세요.") from None

    return app


app = create_app()
