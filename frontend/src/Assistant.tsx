import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Bot, Send } from 'lucide-react'
import { accountRequest } from './Account'
import type { Session } from './Account'
import { formatWithUnit } from './nutrientFormat'

// AI 건강 비서 화면(2026-11-17). 대화는 저장하지 않고 이 화면에만 잠시 보인다.
type ToolCall = { name: string; args: Record<string, unknown>; result: Record<string, unknown> }
type Card = { key: string; label: string; value: number | null; unit: string; missing_count: number; reference: number | null
  reference_type: 'estimate' | 'at_least' | 'under'; percent: number | null; status: string; message: string; source: string; period_total?: number | null }
type Cards = { intent: 'today' | 'week' | 'next_meal'; basis_date: string; start: string; end: string; days_in_period: number
  recorded_days: number; meal_count: number; cards: Card[]; tips: { key: string; action: string }[]; note: string }
type Answer = { question: string; answer: string; provider: string; refused: boolean; notice: string | null; tool_calls: ToolCall[]
  cards?: Cards | null; basis_date?: string; disclaimer?: string }
type Status = { provider: string; notice: string; daily_limit: number; remaining: number }
type Nutrient = { label: string; value: number | null; unit: string; missing_count?: number }

const EXAMPLES = ['이번 주 나트륨 어때?', '어제 단백질 충분해?', '이번 주 운동 얼마나 했어?']
// 빠른 질문 3가지(2026-12-07). 서버 classify_intent가 오늘 요약 / 이번 주 / 다음 끼니로 알아듣는 문장.
const QUICK = [
  { label: '오늘 요약', question: '오늘 나 어떻게 먹었어?' },
  { label: '이번 주 살펴보기', question: '이번 주 어땠어?' },
  { label: '다음 끼니', question: '다음 끼니 뭐 먹을까?' },
]
const INTENT_TITLES: Record<Cards['intent'], string> = { today: '오늘 요약', week: '이번 주 살펴보기', next_meal: '다음 끼니' }
// 판단 보류·기록 없음은 회색, 참고값보다 낮음·높음은 주황(경고가 아니라 '살펴볼 것' 표시)
const CARD_TONE: Record<string, string> = { low: 'attention', high: 'attention', hold_missing: 'muted', hold_unrecorded_days: 'muted', no_records: 'muted', no_reference: 'muted' }
const TOOL_LABELS: Record<string, string> = {
  get_period_nutrition: '기간 영양 합계', get_day_meals: '하루 식사', get_nutrition_review: '영양 구성 검토',
  get_activity_summary: '운동 기록 요약', get_my_reference: '내 참고값',
}
const PROVIDER_LABELS: Record<string, string> = { fake: '기본 설명', gemini: 'Google AI', rule: '안전 안내' }

function Evidence({ call }: { call: ToolCall }) {
  const result = call.result
  const period = result.start ? `${result.start} ~ ${result.end}` : result.date ? String(result.date) : ''
  const totals = (result.totals ?? {}) as Record<string, Nutrient>
  const facts: [string, string][] = []
  if (typeof result.days_in_period === 'number' && typeof result.recorded_days === 'number') facts.push(['기록한 날', `${result.days_in_period}일 중 ${result.recorded_days}일`])
  if (typeof result.record_count === 'number') facts.push(['운동 기록', `${result.record_count}건 · ${result.total_minutes}분`])
  if (typeof result.gross_kcal_estimate === 'number') facts.push(['소모량 추정', formatWithUnit(result.gross_kcal_estimate, 'kcal')])
  if (typeof result.protein_reference_g === 'number') facts.push(['단백질 참고값', formatWithUnit(result.protein_reference_g, 'g')])
  if (typeof result.maintenance_kcal_estimate === 'number') facts.push(['유지 에너지 추정', formatWithUnit(result.maintenance_kcal_estimate, 'kcal')])
  if (typeof result.error === 'string') facts.push(['도구 오류', result.error])
  return <div className="assistant-evidence-item">
    <strong>{TOOL_LABELS[call.name] ?? call.name}</strong>{period && <span> · {period}</span>}
    {facts.length > 0 && <dl>{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>}
    {Object.keys(totals).length > 0 && <table><thead><tr><th>성분</th><th>기록된 합계</th><th>누락</th></tr></thead><tbody>
      {Object.entries(totals).map(([key, n]) => <tr key={key}><th scope="row">{n.label}</th><td>{n.value == null ? '정보 없음' : formatWithUnit(n.value, n.unit)}</td><td>{n.missing_count ? `${n.missing_count}개` : '—'}</td></tr>)}
    </tbody></table>}
    {typeof result.note === 'string' && <small>{result.note}</small>}
  </div>
}

function referenceText(card: Card) {
  if (card.reference == null) return null
  const amount = formatWithUnit(card.reference, card.unit)
  if (card.reference_type === 'estimate') return `유지 에너지 추정 ${amount}`
  return `참고값 ${amount} ${card.reference_type === 'at_least' ? '이상' : '미만'}`
}

function ResultCards({ data }: { data: Cards }) {
  const period = data.start === data.end ? data.start : `${data.start} ~ ${data.end}`
  const valueLabel = data.intent === 'week' ? '기록일 하루 평균' : '오늘 기록'
  return <section className="assistant-cards" aria-label={`${INTENT_TITLES[data.intent]} 결과 카드`}>
    <p className="assistant-cards-head"><strong>{INTENT_TITLES[data.intent]}</strong> · {period} · {data.days_in_period}일 중 {data.recorded_days}일 기록 · 식사 {data.meal_count}건</p>
    <ul className="assistant-card-grid">{data.cards.map(card => <li key={card.key} className={`assistant-card ${CARD_TONE[card.status] ?? ''}`}>
      <span className="assistant-card-label">{card.label}</span>
      <strong className="assistant-card-value">{card.status === 'no_records' ? '기록 없음' : card.value == null ? '정보 없음' : formatWithUnit(card.value, card.unit)}</strong>
      <small>{valueLabel}{card.period_total != null && ` · 합계 ${formatWithUnit(card.period_total, card.unit)}`}{card.missing_count > 0 && ` · 누락 ${card.missing_count}개`}</small>
      {referenceText(card) && <small>{referenceText(card)}{card.percent != null && <> · <b>{card.percent === 0 && (card.value ?? 0) > 0 ? '1% 미만' : `${card.percent}%`}</b></>}</small>}
      <p>{card.message}</p>
      {card.reference != null && <small className="assistant-card-source">출처: {card.source}</small>}
    </li>)}</ul>
    {data.tips.length > 0 && <div className="assistant-tips"><strong>다음 끼니에 살펴볼 것</strong><ul>{data.tips.map(tip => <li key={tip.key}>{tip.action}</li>)}</ul></div>}
    <small className="assistant-cards-note">{data.note}</small>
  </section>
}

export function Assistant({ session, profileId }: { session: Session; profileId: string }) {
  const [status, setStatus] = useState<Status | null>(null)
  const [answers, setAnswers] = useState<Answer[]>([])
  const [question, setQuestion] = useState('')
  const [error, setError] = useState(''), [busy, setBusy] = useState(false)
  const latest = useRef<HTMLHeadingElement | null>(null)
  const loggedIn = Boolean(session.user)
  useEffect(() => {
    if (!loggedIn) return
    let active = true
    accountRequest('/assistant/status', session).then(value => { if (active) setStatus(value) }).catch(() => { if (active) setError('건강 비서 상태를 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요.') })
    return () => { active = false }
  }, [loggedIn, session])
  useEffect(() => { latest.current?.focus() }, [answers.length])

  async function ask(text: string) {
    const value = text.trim()
    if (!value || busy) return
    setBusy(true); setError('')
    try {
      const body = await accountRequest('/assistant/ask', session, { method: 'POST', body: JSON.stringify({ profile_id: profileId, question: value }) })
      setAnswers(list => [...list, { question: value, ...body }])
      setStatus(current => current ? { ...current, remaining: body.remaining } : current)
      setQuestion('')
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  function submit(event: FormEvent<HTMLFormElement>) { event.preventDefault(); void ask(question) }

  if (import.meta.env.MODE === 'demo') return <section className="panel wellness-panel assistant-page"><h1>건강 비서</h1><p>체험판에서는 건강 비서를 제공하지 않아요. 실제 기능 테스트 서버에서 로그인 후 사용할 수 있어요.</p></section>
  return <section className="panel wellness-panel assistant-page" aria-labelledby="assistant-title">
    <header className="page-head"><h1 id="assistant-title">건강 비서</h1>
      <p>내 식사·운동 기록을 계산 도구로 확인하고 쉬운 말로 설명해 드려요. 기록된 값만 설명하며, 진단이나 치료를 대신하지 않습니다.</p></header>
    {!loggedIn ? <p className="assistant-login">로그인하면 내 기록으로 질문할 수 있어요. 오른쪽 위 ‘로그인’에서 가상 계정으로 시작해 보세요.</p> : <>
      <div className="assistant-thread" aria-live="polite">
        {answers.length === 0 && <div className="assistant-empty"><Bot size={28} aria-hidden="true"/><p>이렇게 물어보세요</p>
          <div className="assistant-examples">{EXAMPLES.map(example => <button key={example} type="button" disabled={busy} onClick={() => void ask(example)}>{example}</button>)}</div></div>}
        {answers.map((item, index) => <article key={index} className={`assistant-answer${item.refused ? ' refused' : ''}`}>
          <p className="assistant-question"><span className="sr-only">내 질문: </span>{item.question}</p>
          <h2 ref={index === answers.length - 1 ? latest : undefined} tabIndex={-1}>답변 <span className="assistant-provider">{PROVIDER_LABELS[item.provider] ?? item.provider}</span></h2>
          <p>{item.answer}</p>
          {item.notice && <p className="assistant-notice" role="status">{item.notice}</p>}
          {item.cards && <ResultCards data={item.cards}/>}
          {item.tool_calls.length > 0 && <details><summary>계산 근거 ({item.tool_calls.length})</summary>{item.tool_calls.map((call, i) => <Evidence key={i} call={call}/>)}</details>}
          {(item.basis_date || item.disclaimer) && <p className="assistant-disclaimer">{item.basis_date && <>기준일 {item.basis_date} · </>}{item.disclaimer}</p>}
        </article>)}
      </div>
      {error && <p role="alert" className="inline-error">{error}</p>}
      <form className="assistant-form" onSubmit={submit}>
        <div className="assistant-quick" role="group" aria-label="빠른 질문">{QUICK.map(item => <button key={item.label} type="button" className="assistant-shortcut" disabled={busy || status?.remaining === 0} onClick={() => void ask(item.question)}>{item.label}</button>)}</div>
        <label htmlFor="assistant-question">질문</label>
        <div className="assistant-input"><textarea id="assistant-question" aria-describedby="assistant-data-notice" value={question} maxLength={300} rows={2} placeholder="예: 이번 주 나트륨 어때?" onChange={event => setQuestion(event.target.value)}
          onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void ask(question) } }}/>
          <button type="submit" className="calculate-button" disabled={busy || !question.trim() || status?.remaining === 0}><Send size={17} aria-hidden="true"/>{busy ? '확인 중…' : '보내기'}</button></div>
        <p className="assistant-data-notice" id="assistant-data-notice">{status?.notice ?? '전송 방식을 확인하는 중이에요.'}</p>
        {status && <p className="assistant-remaining">오늘 남은 질문 {status.remaining} / {status.daily_limit}</p>}
      </form>
    </>}
  </section>
}
