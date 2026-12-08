import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api import create_app
from backend.prepare_food_sample import NUTRIENTS


def practice_row(code, name):
    return {**{key: 0 for key in NUTRIENTS}, "FOOD_CD": code, "FOOD_NM": name,
            "NUT_CON_SRTR_QUA": "100g", "SRC_NM": "가상 자료", "CRTR_YMD": None,
            "DATA_PROD_NM": "연습용", "UPDATE_DATE": "2026-11-05",
            "ENERC": 200, "PROT": 10, "FIBTG": None}


class ApiTests(unittest.TestCase):
    def setUp(self):
        # 이름이 같아도 값(여기서는 업체)이 다르면 검색 목록에서 따로 보인다. 완전히 같으면 한 줄로 합친다(2026-12-08).
        self.rows = [practice_row("practice-1", "연습용 두부"),
                     {**practice_row("practice-2", "연습용 두부"), "MAKER_NM": "가상 업체"},
                     practice_row("practice-3", "다른 식품")]
        self.client = TestClient(create_app(rows=self.rows))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)

    def test_food_comparison_sorted_missing_and_pagination(self):
        rows = [practice_row('a','연습용 비교'), practice_row('b','연습용 비교'), practice_row('c','연습용 비교')]
        for row, sodium, protein, fiber in zip(rows, [500,0,None], [10,20,None], [None,0,5]):
            row.update(NAT=sodium,PROT=protein,FIBTG=fiber)
        with TestClient(create_app(rows=rows)) as client:
            result = client.get('/foods/compare', params={'q':'연습용','focus':'sodium'}).json()
            self.assertEqual([r['food_code'] for r in result['items']], ['b','a','c'])
            self.assertEqual(result['items'][0]['nutrients']['sodium']['per_100g'], 0)
            self.assertEqual(result['items'][2]['nutrients']['sodium']['per_100g'], None)
            self.assertEqual(result['items'][0]['nutrients']['sodium']['unit'], 'mg')
            self.assertEqual(result['items'][0]['basis'], '100g')
            result = client.get('/foods/compare', params={'q':'연습용','focus':'fiber','offset':1,'limit':1}).json()
            self.assertEqual(result['total'],3)
            self.assertEqual(result['items'][0]['food_code'],'b')
            self.assertEqual(result['items'][0]['source_row_number'],2)
            self.assertEqual(client.get('/foods/compare',params={'q':'없음'}).json()['total'],0)
            self.assertEqual(client.get('/foods/compare',params={'q':'연습용','focus':'sugar'}).status_code,422)
            self.assertEqual(client.get('/foods/compare',params={'q':'   '}).status_code,422)

    def test_weekly_guidance_privacy_and_no_records(self):
        response = self.client.post('/nutrition/weekly-guidance', json={'end':'2026-01-07'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(response.json()['activity']['plan_status'], 'needs_input')
        invalid = self.client.post('/nutrition/weekly-guidance', json={'private_note':'weekly-private-marker'})
        self.assertEqual(invalid.status_code, 422)
        self.assertNotIn('weekly-private-marker', invalid.text)

    def test_activity_api_and_cache(self):
        from uuid import uuid4
        self.assertEqual(len(self.client.get('/activities').json()['items']), 28)
        value = dict(id=str(uuid4()), date='2020-01-01', age=30, activity_code='17152', weight_kg=70, minutes=30)
        response = self.client.post('/activities/calculate', json=value)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(response.json()['calculation']['gross_kcal'], 98)
        invalid = self.client.post('/activities/calculate', json=value | {'activity_code':'private-activity-marker'})
        self.assertEqual(invalid.status_code, 422)
        self.assertNotIn('private-activity-marker', invalid.text)

    def test_measurement_validation(self):
        from uuid import uuid4
        from datetime import date, timedelta
        value = dict(id=str(uuid4()), measured_on=date.today().isoformat(), weight_kg=70, fat_mass_kg=0)
        response = self.client.post('/measurements/validate', json=value)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['fat_mass_kg'], 0)
        self.assertNotIn('skeletal_muscle_kg', response.json())
        self.assertEqual(response.headers['cache-control'], 'no-store')
        for invalid in [dict(weight_kg=-1), dict(skeletal_muscle_kg=60, fat_mass_kg=20),
                        dict(body_fat_percent=101), dict(measured_on=(date.today()+timedelta(days=2)).isoformat()),
                        dict(private_note='private-measurement-marker')]:
            result = self.client.post('/measurements/validate', json=value | invalid)
            self.assertEqual(result.status_code, 422)
            self.assertNotIn('private-measurement-marker', result.text)

    def test_profile_endpoint_and_private_validation(self):
        payload = dict(age=30, height_cm=170, weight_kg=70, equation_sex='female',
                       activity='inactive', scope_confirmed=True)
        response = self.client.post('/profile/estimate', json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['maintenance_kcal'], 2167)
        response = self.client.post('/profile/estimate', json=payload | {'private_note':'practice-private-marker'})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn('practice-private-marker', response.text)

    def test_nutrition_review_uses_consumed_snapshot_values(self):
        from tests.test_nutrition_review import meal
        response=self.client.post('/nutrition/review',json={'meals':[meal()]})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['macro_status'],'available')
        self.assertEqual(response.headers['cache-control'],'no-store')

    def test_health_and_docs(self):
        self.assertEqual(self.client.get("/health").json()["food_count"], 3)
        self.assertEqual(self.client.get("/docs").status_code, 200)
        schema = self.client.get("/openapi.json").json()
        self.assertIn("/meals/calculate", schema["paths"])

    def test_search_pagination_and_projection(self):
        data = self.client.get("/foods", params={"q": " 두부 ", "offset": 1, "limit": 1}).json()
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["items"][0]["food_code"], "practice-2")
        self.assertEqual(len(data["items"]), 1)
        self.assertNotIn("ENERC", data["items"][0])
        self.assertEqual(self.client.get("/foods", params={"q": "미일치"}).json()["total"], 0)

    def test_search_shows_kind_and_per_100g_to_tell_same_names_apart(self):
        # 2026-12-08: '현미밥' 3개(일반 음식 1, 제품 2)를 구분할 수 없었다 → 종류·분류·100g당 성분을 함께 준다.
        rows = [practice_row("D-rice", "가상 현미밥"), {**practice_row("P-rice", "가상 현미밥"), "FOOD_CAT1_NM": "즉석식품류", "ENERC": 150},
                practice_row("R-rice", "가상 현미밥 쌀")]
        with TestClient(create_app(rows=rows)) as client:
            items = client.get("/foods", params={"q": "가상 현미밥"}).json()["items"]
        self.assertEqual([(i["food_code"], i["kind"]) for i in items], [("D-rice", "dish"), ("P-rice", "product"), ("R-rice", "ingredient")])
        self.assertEqual(items[1]["category"], "즉석식품류")
        self.assertIsNone(items[0]["category"])
        self.assertEqual((items[1]["per_100g"]["energy"], items[0]["per_100g"]["energy"]), (150.0, 200.0))
        self.assertIsNone(items[0]["per_100g"]["fiber"])     # 정보 없음은 0이 아니라 None
        self.assertEqual(items[0]["per_100g"]["fat"], 0.0)   # 0으로 적힌 값은 0
        self.assertEqual(set(items[0]["per_100g"]), {"energy", "protein", "fat", "carbohydrate", "sugar", "fiber", "sodium"})

    def test_identical_foods_show_as_one_row(self):
        # 신라면 5줄처럼 신고 연도·공장만 다르고 값이 모두 같은 식품은 한 줄로, 몇 개를 합쳤는지 함께 준다.
        same = {"MAKER_NM": "가상식품㈜", "FOOD_WEIGHT": 120.0, "FOOD_WEIGHT_UNIT": "g", "ENERC": 417}
        rows = [{**practice_row("P-1", "가상 라면"), **same}, {**practice_row("P-2", "가상 라면"), **same},
                {**practice_row("P-3", "가상 라면"), **same, "NAT": 1}, practice_row("D-1", "가상 라면 국물")]
        with TestClient(create_app(rows=rows)) as client:
            data = client.get("/foods", params={"q": "가상 라면"}).json()
            second = client.get("/foods", params={"q": "가상 라면", "offset": 1, "limit": 1}).json()
        self.assertEqual(data["total"], 3)   # P-1·P-2가 한 줄, 나트륨이 다른 P-3은 따로
        self.assertEqual([(i["food_code"], i["same_count"]) for i in data["items"]], [("P-1", 2), ("P-3", 1), ("D-1", 1)])
        self.assertEqual((second["total"], [i["food_code"] for i in second["items"]]), (3, ["P-3"]))

    def test_search_shows_maker_importer_and_weight(self):
        rows = [{**practice_row("P-a", "가상 즉석밥"), "MAKER_NM": "가상식품㈜", "IMPORTER_NM": None, "FOOD_WEIGHT": 130.0, "FOOD_WEIGHT_UNIT": "g"},
                {**practice_row("P-b", "가상 즉석밥"), "MAKER_NM": None, "IMPORTER_NM": "가상수입㈜", "FOOD_WEIGHT": None, "FOOD_WEIGHT_UNIT": None},
                practice_row("P-c", "가상 즉석밥")]   # 예전 정제본처럼 열이 없는 행
        with TestClient(create_app(rows=rows)) as client:
            items = client.get("/foods", params={"q": "가상 즉석밥"}).json()["items"]
        self.assertEqual([(i["maker"], i["importer"], i["weight"]) for i in items],
                         [("가상식품", None, {"value": 130.0, "unit": "g"}), (None, "가상수입", None), (None, None, None)])
        self.assertEqual(items[0]["maker_official"], "가상식품㈜")
        self.assertEqual([i["serving"] for i in items], [None, None, None])   # 1회 참고량 열이 없으면 None
        self.assertEqual([i["brand"] for i in items], [None, None, None])   # 알려진 브랜드 목록에 없으면 화면에 보이지 않는다

    def test_invalid_search_parameters(self):
        for params in ({"q": " "}, {"q": "두부", "limit": 101}, {"q": "두부", "offset": -1}, {}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get("/foods", params=params).status_code, 422)

    def test_meal_calculation_preserves_missing_zero_and_source_row(self):
        response = self.client.post("/meals/calculate", json={"entries": [
            {"food_code": "practice-2", "intake_g": 150},
            {"food_code": "practice-1", "intake_g": 50}]})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["totals"]["energy"]["known_total"], 400)
        self.assertIsNone(data["totals"]["fiber"]["known_total"])
        self.assertEqual(data["totals"]["sugar"]["known_total"], 0)
        self.assertEqual([f["source_row_number"] for f in data["foods"]], [2, 1])

    def test_invalid_meal_inputs_and_body_not_echoed(self):
        bodies = [{"entries": []}, {"entries": [{"food_code": "practice-1"}]},
                  {"entries": [{"food_code": "practice-1", "intake_g": 100}], "private_note": "private-example"}]
        bodies += [{"entries": [{"food_code": "practice-1", "intake_g": value}]}
                   for value in (-1, "150", True, "private-example")]
        for body in bodies:
            with self.subTest(body=body):
                response = self.client.post("/meals/calculate", json=body)
                self.assertEqual(response.status_code, 422)
                self.assertNotIn("private-example", response.text)

    def test_nonfinite_numbers_are_rejected(self):
        for value in ("NaN", "Infinity", "-Infinity"):
            response = self.client.post("/meals/calculate",
                content='{"entries":[{"food_code":"practice-1","intake_g":' + value + ']}',
                headers={"Content-Type": "application/json"})
            self.assertEqual(response.status_code, 422)

    def test_unknown_code_and_zero_intake(self):
        unknown = self.client.post("/meals/calculate", json={"entries": [
            {"food_code": "unknown", "intake_g": 100}]})
        self.assertEqual(unknown.status_code, 404)
        zero = self.client.post("/meals/calculate", json={"entries": [
            {"food_code": "practice-1", "intake_g": 0}]})
        self.assertEqual(zero.json()["totals"]["energy"]["known_total"], 0)

    def test_missing_data_does_not_start_with_fake_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                with TestClient(create_app(data_path=Path(tmp) / "foods.json")):
                    pass
