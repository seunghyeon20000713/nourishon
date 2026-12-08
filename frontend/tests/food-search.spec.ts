import { expect, test } from '@playwright/test'

// 2026-12-08 개발자 피드백: '현미밥'이 같은 글씨로 3개 나오고 출처·코드 글이 많아 고르기 어렵다.
// → 종류 꼬리표·100g당 열량으로 구분하고, 이름을 누르면 성분 팝업. 출처는 팝업 아래로 옮긴다.
for (const width of [1440, 390]) {
  test(`같은 이름의 음식을 꼬리표·열량·상세 팝업으로 구분 (${width}px)`, async ({ page }) => {
    const errors: string[] = []
    page.on('pageerror', error => errors.push(error.message))
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/#dashboard')
    await page.getByRole('button', { name: '식사 분석', exact: true }).click()
    await page.getByRole('textbox', { name: '음식 이름' }).fill('현미밥')
    await page.getByRole('button', { name: '검색', exact: true }).click()

    const rice = page.locator('.food-row').filter({ has: page.locator('.food-name-button strong').getByText('현미밥', { exact: true }) })
    await expect(rice).toHaveCount(3)
    await expect(rice.nth(0).locator('.food-kind')).toHaveText('일반 음식')
    await expect(rice.nth(0).locator('.food-kcal')).toContainText('172 kcal')
    await expect(rice.nth(1).locator('.food-kind')).toHaveText('제품')
    // 2단계: 업체명·식품 중량으로 같은 이름 제품을 구분한다.
    // 알려진 브랜드만 짧은 이름으로(CJ제일제당). 소비자가 모르는 제조 공장 이름은 보이지 않는다(2026-12-08 개발자 요청).
    await expect(rice.nth(1).locator('.food-company')).toHaveText('CJ제일제당')
    await expect(rice.nth(1).locator('.food-weight')).toHaveText('중량 130g')
    await expect(rice.nth(2).locator('.food-company')).toHaveCount(0)
    await expect(page.locator('.food-list')).not.toContainText('원투나인푸드')
    await expect(page.locator('.food-list')).not.toContainText('㈜')
    await expect(rice.nth(0).locator('.food-category')).toHaveText('밥류')   // 업체가 없는 일반 음식은 분류를 보여 준다
    await expect(rice.nth(0).locator('.food-kcal')).toContainText('표준 1인분(230g)')   // 1인분은 사람마다 달라 '표준'으로 적는다
    // 목록에서는 출처·식품코드를 보이지 않는다.
    await expect(page.locator('.food-list')).not.toContainText('식품의약품안전처')
    await expect(page.locator('.food-list')).not.toContainText('D101-050000000-0001')
    // 가로 넘침 없음
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    await page.screenshot({ path: `../docs/design/food-search/search-list-${width}.png` })

    await rice.nth(1).getByRole('button', { name: '현미밥 CJ제일제당 자세히 보기' }).click()
    const dialog = page.getByRole('dialog', { name: '현미밥' })
    await expect(dialog).toBeVisible()
    await expect(dialog.getByRole('row', { name: /열량/ })).toContainText('150 kcal')
    await expect(dialog.getByRole('row', { name: /식이섬유/ })).toContainText('정보 없음')   // 결측은 0이 아니다
    await expect(dialog).toContainText('같은 이름이라도 제품마다 성분이 달라요')
    await expect(dialog).toContainText('출처: 식품의약품안전처')
    await expect(dialog.locator('.food-detail-facts')).toContainText('CJ제일제당')
    await page.screenshot({ path: `../docs/design/food-search/detail-${width}.png` })

    await expect(dialog).toContainText('1회 섭취참고량')
    await dialog.getByRole('button', { name: '1개(130g) 담기' }).click()   // 포장 1개로 담으면 섭취량이 130으로 채워진다
    await expect(dialog).toBeHidden()
    await expect(page.locator('.entries')).toContainText('현미밥')
    const amount = page.getByRole('spinbutton', { name: '현미밥 섭취량' })
    await expect(amount).toHaveValue('130')
    // 개수 버튼(½개 = 65g)과 g 직접 입력
    await page.getByRole('group', { name: '현미밥 양 고르기' }).getByRole('button', { name: /^½개/ }).click()
    await expect(amount).toHaveValue('65')
    await amount.fill('90')
    await expect(page.locator('.portion-estimate')).toContainText('약 135 kcal')   // 150 × 90 ÷ 100
    await expect(rice.nth(1).locator('.add-button')).toHaveText('담김')
    await expect(rice.nth(0).locator('.add-button')).toHaveText('추가')   // 다른 현미밥은 그대로

    await rice.nth(0).getByRole('button', { name: '현미밥 자세히 보기', exact: true }).click()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toBeHidden()
    expect(errors).toEqual([])
  })
}

test('라면은 1봉지, 큰 시리얼 상자는 1회 참고량이 기본이고 g을 직접 적을 수 있다', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 900 })
  await page.goto('/#dashboard')
  await page.getByRole('button', { name: '식사 분석', exact: true }).click()
  const search = async (q: string) => { await page.getByRole('textbox', { name: '음식 이름' }).fill(q); await page.getByRole('button', { name: '검색', exact: true }).click() }
  const rowNamed = (name: string) => page.locator('.food-row').filter({ has: page.locator('.food-name-button strong').getByText(name, { exact: true }) })

  // 신라면: 값이 같은 신고 4건은 한 줄로. 식이섬유가 분석된 1건(0.5g)은 '정보 없음'과 달라 따로 둔다 → 5줄이 2줄로.
  // 1개(120g) 500kcal = 417 × 120 ÷ 100
  await search('신라면')
  await expect(rowNamed('신라면')).toHaveCount(2)
  await expect(rowNamed('신라면').first().locator('.food-kcal')).toContainText('500 kcal')
  await expect(rowNamed('신라면').first().locator('.food-kcal')).toContainText('1개(120g)')
  await rowNamed('신라면').first().getByRole('button', { name: /자세히 보기/ }).click()
  await expect(page.getByRole('dialog')).toContainText('값이 모두 같은 신고 4건을 하나로 보여 줘요')
  await page.keyboard.press('Escape')
  await page.screenshot({ path: '../docs/design/food-search/ramen-390.png' })

  // 콘푸로스트 600g 상자: 기본은 1회 참고량 30g, 포장 전체는 고를 수만 있게
  await search('콘푸로스트')
  const cereal = rowNamed('콘푸로스트').first()
  await expect(cereal.locator('.food-kcal')).toContainText('1회 참고량(30g)')
  await cereal.getByRole('button', { name: /자세히 보기/ }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('button', { name: /포장 전체\(600g\) 담기/ })).toBeVisible()
  await dialog.getByRole('button', { name: /1회 참고량\(30g\) 담기/ }).click()
  const amount = page.getByRole('spinbutton', { name: '콘푸로스트 섭취량' })
  await expect(amount).toHaveValue('30')
  const chips = page.getByRole('group', { name: '콘푸로스트 양 고르기' })
  await expect(chips.getByRole('button', { name: /개/ })).toHaveCount(0)   // 큰 상자는 '개' 버튼 없음
  await chips.getByRole('button', { name: /^2회/ }).click()
  await expect(amount).toHaveValue('60')
  await amount.fill('45')   // 덜어 먹은 양을 g으로 직접
  await expect(amount).toHaveValue('45')
  await page.screenshot({ path: '../docs/design/food-search/cereal-entry-390.png', fullPage: true })
})

