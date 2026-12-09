// 음식 검색 결과를 눌렀을 때 뜨는 상세 팝업(2026-12-08).
// 같은 이름이 여러 개일 때(예: 현미밥 = 일반 음식 1 + 제품 2) 종류·100g당 성분을 보고 고를 수 있게 한다.
// 출처는 검색 목록에서 빼는 대신 여기 아래에 남긴다(공식 출처 표시 원칙).
import { useEffect, useRef } from 'react'
import { Check, Plus, X } from 'lucide-react'
import { formatAmount } from './nutrientFormat'
import { portionOptions } from './portions'

export type FoodKind = 'dish' | 'ingredient' | 'product'
export type PerHundred = Partial<Record<'energy' | 'protein' | 'fat' | 'carbohydrate' | 'sugar' | 'fiber' | 'sodium', number | null>>
export type SearchFood = { food_code: string; food_name: string; basis: string; source_name: string | null; updated_date: string | null
  kind?: FoodKind; category?: string | null; per_100g?: PerHundred
  maker?: string | null; importer?: string | null; brand?: string | null; weight?: { value: number; unit: 'g' | 'mL' } | null
  serving?: { value: number; unit: 'g' | 'mL' } | null; same_count?: number }

export const KIND_LABELS: Record<FoodKind, string> = { dish: '일반 음식', ingredient: '식재료', product: '제품' }
// 음식(D) 중 브랜드(가게 이름)가 있는 것은 프랜차이즈·외식 메뉴(예: 스타벅스 음료)라 '외식'으로 보여 준다.
export const kindLabel = (food: SearchFood) => food.kind === 'dish' && food.brand ? '외식' : food.kind ? KIND_LABELS[food.kind] : ''
/** 화면에 보이는 브랜드. 제조 공장 이름은 보여 주지 않는다(2026-12-08 개발자 요청: 일반 사용자가 아는 브랜드만). */
export const companyText = (food: SearchFood) => food.brand ?? null
export const weightText = (food: SearchFood) => food.weight ? `${formatAmount(food.weight.value, food.weight.unit === 'mL' ? 'g' : food.weight.unit)}${food.weight.unit}` : null
const KIND_HELP: Record<FoodKind, string> = {
  dish: '일반적인 조리 음식 기준이에요. 표준 1인분은 식약처 자료의 표준 중량이에요. 먹은 양이 다르면 담은 뒤 g으로 고쳐 주세요.',
  ingredient: '조리하지 않은 재료 기준이에요.',
  product: '회사에서 만든 가공식품이에요. 같은 이름이라도 제품마다 성분이 달라요. 포장지의 영양정보와 비교해 보세요.',
}
const RESTAURANT_HELP = '프랜차이즈·외식 메뉴예요. 같은 이름이라도 가게마다 성분이 달라요.'
const ROWS = [['energy', '열량', 'kcal'], ['carbohydrate', '탄수화물', 'g'], ['protein', '단백질', 'g'], ['fat', '지방', 'g'],
  ['sugar', '당류', 'g'], ['fiber', '식이섬유', 'g'], ['sodium', '나트륨', 'mg']] as const

/** 100g당 값 표시. 정보가 없으면(null·없음) 0이 아니라 '정보 없음'. */
export function perHundredText(food: SearchFood, key: keyof PerHundred, unit: string) {
  const value = food.per_100g?.[key]
  return typeof value === 'number' ? `${formatAmount(value, unit)} ${unit}` : '정보 없음'
}

export function FoodDetail({ food, added, onAdd, onClose }: { food: SearchFood | null; added: boolean; onAdd: (food: SearchFood, grams?: string) => void; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const element = dialog.current
    if (!element) return
    if (food && !element.open) element.showModal()
    if (!food && element.open) element.close()
  }, [food])
  return <dialog ref={dialog} className="food-detail" aria-labelledby="food-detail-title" onClose={onClose}
    onClick={event => { if (event.target === dialog.current) onClose() }}>
    {food && <div className="food-detail-body">
      <div className="food-detail-head">
        <div>
          {food.kind && <span className={`food-kind ${food.kind}`}>{kindLabel(food)}</span>}
          {food.category && <span className="food-category">{food.category}</span>}
          <h2 id="food-detail-title">{food.food_name}</h2>
        </div>
        <button className="food-detail-close" onClick={onClose} aria-label="닫기"><X size={18} /></button>
      </div>
      {(companyText(food) || weightText(food) || food.serving) && <dl className="food-detail-facts">
        {companyText(food) && <><dt>브랜드</dt><dd>{companyText(food)}</dd></>}
        {weightText(food) && <><dt>식품 중량</dt><dd>{weightText(food)}</dd></>}
        {food.serving && <><dt>1회 섭취참고량</dt><dd>{formatAmount(food.serving.value, 'g')}{food.serving.unit}</dd></>}
      </dl>}
      {(food.same_count ?? 1) > 1 && <p className="food-detail-note">값이 모두 같은 신고 {food.same_count}건을 하나로 보여 줘요.</p>}
      {food.kind && <p className="food-detail-help">{food.kind === 'dish' && food.brand ? RESTAURANT_HELP : KIND_HELP[food.kind]}
        {food.weight && ' 식품 중량은 식약처 자료에 적힌 포장 무게예요.'}{food.serving && ' 1회 섭취참고량은 식품 종류별 기준이에요.'}</p>}
      <table className="food-detail-table">
        <caption>100g당 영양성분 · 정보 없음과 0은 달라요</caption>
        <tbody>{ROWS.map(([key, label, unit]) => <tr key={key} className={key === 'energy' ? 'energy' : ''}>
          <th scope="row">{label}</th><td>{perHundredText(food, key, unit)}</td></tr>)}</tbody>
      </table>
      {added ? <button className="food-detail-add" disabled><Check size={16} /> 이미 담았어요</button> : <div className="food-detail-actions">
        {portionOptions(food).map((portion, index) => <button key={portion.key} className={index ? 'food-detail-add secondary' : 'food-detail-add'}
          onClick={() => { onAdd(food, String(portion.grams)); onClose() }}><Plus size={16} /> {portion.label} 담기</button>)}
        <p className="food-detail-note">담은 뒤 ‘나의 한 끼’에서 g을 직접 고칠 수 있어요.</p>
      </div>}
      <p className="food-detail-source">출처: {food.source_name ?? '정보 없음'}{food.updated_date ? ` · 갱신 ${food.updated_date}` : ''}</p>
    </div>}
  </dialog>
}
