// 음식 검색 결과를 눌렀을 때 뜨는 상세 팝업(2026-12-08).
// 같은 이름이 여러 개일 때(예: 현미밥 = 일반 음식 1 + 제품 2) 종류·100g당 성분을 보고 고를 수 있게 한다.
// 출처는 검색 목록에서 빼는 대신 여기 아래에 남긴다(공식 출처 표시 원칙).
import { useEffect, useRef } from 'react'
import { Check, Plus, X } from 'lucide-react'
import { formatAmount } from './nutrientFormat'

export type FoodKind = 'dish' | 'ingredient' | 'product'
export type PerHundred = Partial<Record<'energy' | 'protein' | 'fat' | 'carbohydrate' | 'sugar' | 'fiber' | 'sodium', number | null>>
export type SearchFood = { food_code: string; food_name: string; basis: string; source_name: string | null; updated_date: string | null
  kind?: FoodKind; category?: string | null; per_100g?: PerHundred }

export const KIND_LABELS: Record<FoodKind, string> = { dish: '일반 음식', ingredient: '식재료', product: '제품' }
const KIND_HELP: Record<FoodKind, string> = {
  dish: '일반적인 조리 음식 기준이에요. 집·식당마다 재료와 양이 다를 수 있어요.',
  ingredient: '조리하지 않은 재료 기준이에요.',
  product: '회사에서 만든 가공식품이에요. 같은 이름이라도 제품마다 성분이 달라요. 포장지의 영양정보와 비교해 보세요.',
}
const ROWS = [['energy', '열량', 'kcal'], ['carbohydrate', '탄수화물', 'g'], ['protein', '단백질', 'g'], ['fat', '지방', 'g'],
  ['sugar', '당류', 'g'], ['fiber', '식이섬유', 'g'], ['sodium', '나트륨', 'mg']] as const

/** 100g당 값 표시. 정보가 없으면(null·없음) 0이 아니라 '정보 없음'. */
export function perHundredText(food: SearchFood, key: keyof PerHundred, unit: string) {
  const value = food.per_100g?.[key]
  return typeof value === 'number' ? `${formatAmount(value, unit)} ${unit}` : '정보 없음'
}

export function FoodDetail({ food, added, onAdd, onClose }: { food: SearchFood | null; added: boolean; onAdd: (food: SearchFood) => void; onClose: () => void }) {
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
          {food.kind && <span className={`food-kind ${food.kind}`}>{KIND_LABELS[food.kind]}</span>}
          {food.category && <span className="food-category">{food.category}</span>}
          <h2 id="food-detail-title">{food.food_name}</h2>
        </div>
        <button className="food-detail-close" onClick={onClose} aria-label="닫기"><X size={18} /></button>
      </div>
      {food.kind && <p className="food-detail-help">{KIND_HELP[food.kind]}</p>}
      <table className="food-detail-table">
        <caption>100g당 영양성분 · 정보 없음과 0은 달라요</caption>
        <tbody>{ROWS.map(([key, label, unit]) => <tr key={key} className={key === 'energy' ? 'energy' : ''}>
          <th scope="row">{label}</th><td>{perHundredText(food, key, unit)}</td></tr>)}</tbody>
      </table>
      <button className="food-detail-add" disabled={added} onClick={() => { onAdd(food); onClose() }}>
        {added ? <><Check size={16} /> 이미 담았어요</> : <><Plus size={16} /> 이 음식 담기</>}
      </button>
      <p className="food-detail-source">출처: {food.source_name ?? '정보 없음'}{food.updated_date ? ` · 갱신 ${food.updated_date}` : ''}</p>
    </div>}
  </dialog>
}
