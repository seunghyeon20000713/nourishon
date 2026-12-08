import { expect, test } from '@playwright/test'
import { goToView } from './ui'

// 2026-12-08 음식 기록 화면 다듬기(A). 점검표: docs/design/meal-screen/README.md
// 휴대폰에서 '추가'를 눌러도 '나의 한 끼'가 검색 결과 아래 멀리 있어 안 보이던 문제 등.
const CAPTURE = '../docs/design/meal-screen/after-A'

test('휴대폰: 담은 음식 띠·진행 단계·계산 전 빈 카드 없음·칩 줄이기', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#dashboard')
  await goToView(page, '식사 분석')

  const steps = page.getByRole('list', { name: '기록 순서' })
  await expect(steps.locator('[aria-current=step]')).toContainText('음식 찾기')
  await expect(page.locator('.nutrient-card')).toHaveCount(0)   // 계산 전 빈 카드 7장을 보여 주지 않는다
  await expect(page.getByText('계산 전', { exact: true })).toHaveCount(0)
  for (const english of ['FOOD DIARY', 'MY MEAL', 'A CLOSER LOOK AT YOUR MEAL']) await expect(page.getByText(english)).toHaveCount(0)
  await expect(page.getByText('오른쪽에서')).toHaveCount(0)
  await page.screenshot({ path: `${CAPTURE}/1-empty-390.png`, fullPage: true })

  await page.getByRole('textbox', { name: '음식 이름' }).fill('현미밥')
  await page.getByRole('button', { name: '검색', exact: true }).click()
  await page.locator('.food-row').first().waitFor()
  await expect(page.locator('.food-symbol')).toHaveCount(0)
  await expect(page.locator('.meal-dock')).toHaveCount(0)   // 아직 담은 음식이 없으면 띠도 없다
  await page.getByRole('button', { name: '현미밥 CJ제일제당 추가' }).click()

  const dock = page.getByRole('button', { name: /담은 음식 1개, 먹은 양 고르러 가기/ })
  await expect(dock).toBeVisible()
  await expect(dock).toContainText('약 195 kcal')
  await expect(steps.locator('[aria-current=step]')).toContainText('먹은 양 고르기')
  await page.screenshot({ path: `${CAPTURE}/2-added-dock-390.png` })   // 실제 휴대폰 한 화면

  await dock.click()
  await expect(page.locator('#meal-title')).toBeFocused()
  await expect(page.locator('#meal-title')).toBeInViewport()
  await expect(dock).toBeHidden()   // '나의 한 끼'가 보이면 띠는 사라진다

  // 기본 단위(1개)만 ½·1·2, 1회 참고량은 1만, 그리고 100g → 5개(예전 7개)
  const chips = page.getByRole('group', { name: '현미밥 양 고르기' }).getByRole('button')
  await expect(chips).toHaveText([/^½개/, /^1개/, /^2개/, /^1회/, /^100g/])
  await page.screenshot({ path: `${CAPTURE}/3-meal-390.png` })

  await page.getByRole('button', { name: /영양 합계 계산/ }).click()
  await expect(page.locator('.nutrient-card')).toHaveCount(7)
  await expect(steps.locator('[aria-current=step]')).toContainText('영양 확인')
  await page.screenshot({ path: `${CAPTURE}/4-result-390.png`, fullPage: true })
  expect(errors).toEqual([])
})

test('데스크톱: 담은 음식 띠는 보이지 않는다(나의 한 끼가 옆에 있음)', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/#dashboard')
  await goToView(page, '식사 분석')
  await page.getByRole('textbox', { name: '음식 이름' }).fill('현미밥')
  await page.getByRole('button', { name: '검색', exact: true }).click()
  await page.getByRole('button', { name: '현미밥 CJ제일제당 추가' }).click()
  await expect(page.locator('.meal-dock')).toBeHidden()
  await page.screenshot({ path: `${CAPTURE}/3-added-1440.png`, fullPage: true })
})
