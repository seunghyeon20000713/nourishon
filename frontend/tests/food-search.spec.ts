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

    await dialog.getByRole('button', { name: '130g으로 담기' }).click()   // 식품 중량으로 담으면 섭취량이 130으로 채워진다
    await expect(dialog).toBeHidden()
    await expect(page.locator('.entries')).toContainText('현미밥')
    await expect(page.getByRole('spinbutton', { name: '현미밥 섭취량' })).toHaveValue('130')
    await expect(rice.nth(1).locator('.add-button')).toHaveText('담김')
    await expect(rice.nth(0).locator('.add-button')).toHaveText('추가')   // 다른 현미밥은 그대로

    await rice.nth(0).getByRole('button', { name: '현미밥 자세히 보기', exact: true }).click()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toBeHidden()
    expect(errors).toEqual([])
  })
}
