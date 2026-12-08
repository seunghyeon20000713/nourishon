// 먹은 양을 '1개'·'1회'처럼 고르기 위한 규칙(서비스 자체 규칙, 2026-12-08).
// 영양 계산은 그대로 '100g당 값 × 섭취량(g) ÷ 100'이다. 여기서는 사람이 고른 단위를 g으로 바꿔 줄 뿐이다.
// - 1개: 식약처 '식품중량'(포장 하나의 무게). 큰 포장(시리얼 상자 등)은 한 번에 다 먹지 않으므로 '1개'를 기본으로 하지 않는다.
// - 1회: 식약처 '1회 섭취참고량'(식품 종류별 기준, 예: 과자 30g). 제품마다 다른 값이 아니다.
// - mL로 적힌 무게는 밀도 없이 g으로 바꾸지 않으므로 쓰지 않는다.
import { formatAmount } from './nutrientFormat'
import type { SearchFood } from './FoodDetail'

export type Portion = { key: 'package' | 'serving' | 'hundred'; label: string; grams: number; unit: string }

/** 셀 때 쓰는 말: 일반 음식은 '인분'(식품중량 = 1인분 무게), 제품·재료는 '개'. */
export const packageUnit = (food: SearchFood) => food.kind === 'dish' ? '인분' : '개'

// 1회 섭취참고량이 없을 때 '한 번에 먹는 포장'으로 볼 최대 무게. 그보다 크면 덜어 먹는 큰 포장으로 본다.
const SINGLE_PACKAGE_MAX_G = 500
// 포장 무게가 1회 섭취참고량의 2배 이하면 한 번에 먹는 포장으로 본다(예: 라면 120g / 기준 120g).
const SINGLE_PACKAGE_SERVING_RATIO = 2

const gramsOf = (amount?: { value: number; unit: 'g' | 'mL' } | null) => amount && amount.unit === 'g' && amount.value > 0 ? amount.value : null

/** 포장 하나를 한 번에 먹는 식품인지(라면 1봉지 ○, 시리얼 1상자 ×). */
export function isSinglePackage(food: SearchFood) {
  const weight = gramsOf(food.weight), serving = gramsOf(food.serving)
  if (!weight) return false
  if (food.kind === 'dish') return true   // 일반 음식의 식품중량은 표준 1인분 무게(국밥 900g처럼 국물 포함이면 클 수 있다)
  return serving ? weight <= serving * SINGLE_PACKAGE_SERVING_RATIO : weight <= SINGLE_PACKAGE_MAX_G
}

/** 고를 수 있는 양. 첫 번째가 기본값이다. 항상 100g이 들어 있고, g 직접 입력은 화면에서 따로 받는다. */
export function portionOptions(food: SearchFood): Portion[] {
  const weight = gramsOf(food.weight), serving = gramsOf(food.serving)
  const options: Portion[] = []
  const unit = packageUnit(food)
  // 일반 음식의 1인분은 사람마다 다르므로 '표준 1인분'(식약처 표준 중량)이라고 분명히 적는다(2026-12-08 개발자 요청).
  const pack: Portion | null = weight ? { key: 'package', label: `${food.kind === 'dish' ? '표준 1인분' : '1개'}(${formatAmount(weight, 'g')}g)`, grams: weight, unit } : null
  const once: Portion | null = serving ? { key: 'serving', label: `1회 참고량(${formatAmount(serving, 'g')}g)`, grams: serving, unit: '회' } : null
  // 순서 = 기본값 순서: 한 번에 먹는 포장(1개·표준 1인분) → 1회 참고량 → 100g → 큰 포장 전체(고를 수만 있게 맨 뒤)
  if (pack && isSinglePackage(food)) options.push(pack)
  if (once) options.push(once)
  if (!options.some(option => option.grams === 100)) options.push({ key: 'hundred', label: '100g', grams: 100, unit: 'g' })
  if (pack && !isSinglePackage(food)) options.push({ ...pack, label: `포장 전체(${formatAmount(weight!, 'g')}g)` })
  return options
}

/** 목록에 크게 보여 줄 기준: 기본 양과 그 열량. 열량 정보가 없거나 기본이 100g이면 null(→ 100g당만 보여 줌). */
export function mainPortion(food: SearchFood) {
  const first = portionOptions(food)[0]
  const energy = food.per_100g?.energy
  if (first.key === 'hundred' || typeof energy !== 'number') return null
  return { ...first, kcal: energy * first.grams / 100 }
}
