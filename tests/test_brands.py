"""화면용 짧은 업체명과 '알려진 브랜드만 보이기' 규칙(2026-12-08 개발자 요청)."""
import unittest

from backend.brands import known_brand
from backend.food_search import brand_of, short_company


class ShortCompanyTests(unittest.TestCase):
    def test_removes_legal_forms_and_trailing_notes(self):
        for name, short in [('씨제이제일제당㈜', '씨제이제일제당'), ('농업회사법인(주)원투나인푸드', '원투나인푸드'),
                            ('(주)이든에프앤씨(진천공장)', '이든에프앤씨'), ('주식회사 오뚜기', '오뚜기'), ('백호식품(주)', '백호식품'),
                            ('서울우유협동조합', '서울우유협동조합'),   # 협동조합은 이름의 일부
                            ('ABC FOODS CO., LTD.', 'ABC FOODS'), ('㈜', '㈜')]:   # 다 지우면 빈칸 → 원래 이름
            with self.subTest(name=name):
                self.assertEqual(short_company(name), short)
        self.assertIsNone(short_company(None))


class KnownBrandTests(unittest.TestCase):
    def test_known_brands_with_factory_names(self):
        for maker, brand in [('씨제이제일제당', 'CJ제일제당'), ('씨제이제일제당 진천BLOSSOM CAMPUS', 'CJ제일제당'),
                             ('오뚜기라면', '오뚜기'), ('에스피씨삼립 청주공장', 'SPC삼립'), ('크라운제과진천공장', '크라운'),
                             ('파리크라상/ 파리크라상 신공장', None), ('농심켈로그', '켈로그')]:
            with self.subTest(maker=maker):
                self.assertEqual(known_brand(maker), brand)

    def test_unknown_factories_and_other_companies_are_hidden(self):
        # 납품·급식 공장, 그리고 알려진 이름으로 시작하지만 다른 회사인 경우는 보이지 않는다.
        for maker in ['이든에프앤씨', '원투나인푸드', '쿡베이스', '대상다이브스', '오리온농협', '동서바이오팜', None]:
            with self.subTest(maker=maker):
                self.assertIsNone(known_brand(maker))

    def test_restaurant_menu_keeps_shop_name_and_products_use_the_list(self):
        self.assertEqual(brand_of({'FOOD_CD': 'D202-1', 'MAKER_NM': 'KFC'}), 'KFC')
        self.assertEqual(brand_of({'FOOD_CD': 'P123-1', 'MAKER_NM': '씨제이제일제당㈜'}), 'CJ제일제당')
        self.assertIsNone(brand_of({'FOOD_CD': 'P123-2', 'MAKER_NM': '(주)이든에프앤씨(진천공장)'}))
        self.assertIsNone(brand_of({'FOOD_CD': 'P123-3'}))   # 업체명 열이 없는 예전 정제본


if __name__ == '__main__':
    unittest.main()
