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

// 2026-12-08 B: '언제 드셨나요?'(날짜·끼니)를 담은 음식 바로 아래에서 고르고, 버튼 하나로 계산+기록한다(예전 3번).
test('끼니를 고르고 버튼 하나로 기록한다(계산 버튼을 먼저 누르지 않아도 됨)', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-12-08T03:30:00Z'))   // 한국 시각 12:30 → 기본 끼니 '점심'
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#dashboard')
  await goToView(page, '식사 분석')
  await page.getByRole('textbox', { name: '음식 이름' }).fill('현미밥')
  await page.getByRole('button', { name: '검색', exact: true }).click()
  await page.getByRole('button', { name: '현미밥 CJ제일제당 추가' }).click()
  await page.getByRole('button', { name: /담은 음식 1개/ }).click()
  await expect(page.locator('#meal-title')).toBeInViewport()
  await page.locator('.meal-when').scrollIntoViewIfNeeded()

  const kinds = page.getByRole('radiogroup', { name: '식사 구분' })
  await expect(kinds.getByRole('radio', { name: '점심' })).toHaveAttribute('aria-checked', 'true')
  await expect(page.getByRole('button', { name: '오늘', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await page.screenshot({ path: `${CAPTURE.replace('after-A', 'after-B')}/1-when-390.png` })

  await page.getByRole('button', { name: '어제', exact: true }).click()
  await kinds.getByRole('radio', { name: '저녁' }).click()
  await expect(page.getByLabel('식사 날짜')).toHaveValue('2026-12-07')
  const calculated = page.waitForResponse(response => response.url().endsWith('/api/meals/calculate') && response.ok())
  await page.getByRole('button', { name: '어제 저녁으로 기록하기' }).click()
  await calculated
  await expect(page.getByRole('status').filter({ hasText: '어제 저녁에 기록했어요.' })).toBeVisible()
  await expect(page.getByRole('button', { name: '어제 저녁에 기록했어요' })).toBeDisabled()   // 같은 기록을 두 번 넣지 않게
  await expect(page.locator('.energy-card .nutrient-value')).toHaveText('195 kcal')
  await page.screenshot({ path: `${CAPTURE.replace('after-A', 'after-B')}/2-saved-390.png`, fullPage: true })

  await page.getByRole('button', { name: '기록 관리에서 보기' }).click()
  await expect(page.getByRole('heading', { name: /저녁/ })).toBeVisible()
  await expect(page.getByLabel('조회 날짜')).toHaveValue('2026-12-07')
})
