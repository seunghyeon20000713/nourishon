import { formatAmount } from './nutrientFormat'
import { Account } from './Account'
import type { Session } from './Account'
import { useServerProfiles } from './serverProfiles'
import { Exercise } from './Exercise'
import { Assistant } from './Assistant'
import { FoodDetail, companyText, kindLabel, perHundredText, weightText } from './FoodDetail'
import type { SearchFood } from './FoodDetail'
import { isSinglePackage, mainPortion, portionOptions } from './portions'
import { Profile, History, Insights, today } from './Wellness'
import { useLocalProfiles } from './localProfiles'
const Dashboard = lazy(()=>import('./Dashboard').then(m=>({default:m.Dashboard})))
import type { Calculation } from './Wellness'
import { useEffect, useRef, useState, lazy, Suspense } from 'react'
import type { FormEvent } from 'react'
import { Menu, X, Activity, ArrowLeft, ArrowRight, ArrowUpRight, Check, ChevronRight,
  CircleAlert, CircleHelp, Flame, Leaf, LoaderCircle, Plus, Salad, Search,
  ShieldCheck, Trash2, UserRound, Utensils, ChartColumn, CalendarDays, TrendingUp, Settings, ChevronDown, SlidersHorizontal, MessageCircle } from 'lucide-react'

type Food = SearchFood
type SearchData = { total: number; offset: number; limit: number; items: Food[] }
type Entry = { food: Food; grams: string }
const PAGE_SIZE = 8
// 읽기 이름: 같은 이름 제품이 여러 개일 때 화면 읽기 프로그램에서도 구분되게 업체명을 붙인다(2026-12-08).
const readName = (food: Food) => [food.food_name, companyText(food)].filter(Boolean).join(' ')
const nutrientLabels = [ ['energy', '열량'], ['protein', '단백질'], ['fat', '지방'],
  ['carbohydrate', '탄수화물'], ['sugar', '당류'], ['fiber', '식이섬유'], ['sodium', '나트륨'] ]
// 기본 끼니는 지금 시각(한국)으로 고른다(서비스 자체 규칙, 2026-12-08). 사용자가 언제든 바꿀 수 있다.
const MEAL_KINDS = ['아침', '점심', '저녁', '간식'] as const
export function kindForHour(hour: number) { return hour >= 5 && hour < 10 ? '아침' : hour >= 10 && hour < 15 ? '점심' : hour >= 15 && hour < 21 ? '저녁' : '간식' }
const seoulHour = () => Number(new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Seoul', hour: 'numeric', hourCycle: 'h23' }).format(new Date()))
const yesterday = () => { const d = new Date(`${today()}T00:00:00Z`); d.setUTCDate(d.getUTCDate() - 1); return d.toISOString().slice(0, 10) }
const dayLabel = (date: string) => date === today() ? '오늘' : date === yesterday() ? '어제' : `${Number(date.slice(5, 7))}월 ${Number(date.slice(8, 10))}일`
const format = (n: number) => new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 3 }).format(n)

export default function App() {
  useEffect(()=>{
    const panels=()=>document.querySelectorAll<HTMLDetailsElement>('.profile-tools[open],#account-tools[open]')
    const closeOutside=(event:PointerEvent)=>panels().forEach(panel=>{if(!panel.contains(event.target as Node))panel.open=false})
    const escape=(event:KeyboardEvent)=>{if(event.key==='Escape')panels().forEach(panel=>{panel.open=false;panel.querySelector('summary')?.focus()})}
    document.addEventListener('pointerdown',closeOutside);document.addEventListener('keydown',escape)
    return()=>{document.removeEventListener('pointerdown',closeOutside);document.removeEventListener('keydown',escape)}
  },[])
  return <Account>{(session,onPending)=><Workspace key={session.user?.id??'local'} session={session} onPending={onPending}/>}</Account>
}
function Workspace({session,onPending}:{session:Session;onPending:(n:number)=>void}) {
  const [view,setView] = useState('dashboard')
  const [menuOpen,setMenuOpen] = useState(false)
  const menuToggle = useRef<HTMLButtonElement>(null)
  useEffect(()=>{
    const home=()=>{if(window.location.hash==='#dashboard'){setView('dashboard');setMenuOpen(false)}}
    window.addEventListener('hashchange',home)
    return()=>window.removeEventListener('hashchange',home)
  },[])
  useEffect(()=>{
    const escape=(event:KeyboardEvent)=>{if(event.key==='Escape'&&menuOpen){setMenuOpen(false);menuToggle.current?.focus()}}
    document.addEventListener('keydown',escape)
    return()=>document.removeEventListener('keydown',escape)
  },[menuOpen])
  const [historyDay,setHistoryDay] = useState(today())
  const localProfiles = useLocalProfiles()
  const serverProfiles = useServerProfiles(session)
  useEffect(()=>{onPending(serverProfiles.saving)},[serverProfiles.saving,onPending])
  const {data,setData,profiles,activeId,register,select,persist,setPersist,storageError} = session.user ? serverProfiles : localProfiles
  const [nickname,setNickname] = useState('')
  const [mealDate,setMealDate] = useState(today())
  const [mealKind,setMealKind] = useState<string>(()=>kindForHour(seoulHour()))
  const [saved,setSaved] = useState(false)
  const [health, setHealth] = useState<{ status: 'loading' | 'ok' | 'error'; count?: number }>({ status: 'loading' })
  const [connectionAttempt, setConnectionAttempt] = useState(0)
  const [query, setQuery] = useState('')
  const [searchedQuery, setSearchedQuery] = useState('')
  const [results, setResults] = useState<SearchData | null>(null)
  const [detail, setDetail] = useState<Food | null>(null)
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState('')
  const [entries, setEntries] = useState<Entry[]>([])
  const [calculation, setCalculation] = useState<Calculation | null>(null)
  const [calculating, setCalculating] = useState(false)
  const [calculationError, setCalculationError] = useState('')
  const searchController = useRef<AbortController | null>(null)
  const calculationController = useRef<AbortController | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    setHealth({ status: 'loading' })
    fetch('/api/health', { signal: controller.signal })
      .then(r => { if (!r.ok) throw new Error(); return r.json() })
      .then(data => setHealth({ status: 'ok', count: data.food_count }))
      .catch(() => { if (!controller.signal.aborted) setHealth({ status: 'error' }) })
    return () => controller.abort()
  }, [connectionAttempt])

  useEffect(() => {
    searchController.current?.abort(); calculationController.current?.abort()
    setEntries([]); setCalculation(null); setResults(null); setQuery('');setSearching(false)
    setCalculating(false);setSaved(false);setCalculationError('');setSearchError('')
  }, [activeId])

  useEffect(() => () => { searchController.current?.abort(); calculationController.current?.abort() }, [])

  async function search(term: string, offset = 0) {
    const keyword = term.trim()
    if (!keyword) { setSearchError('음식 이름을 입력해주세요.'); setResults(null); return }
    searchController.current?.abort()
    const controller = new AbortController()
    searchController.current = controller
    setSearching(true); setSearchError(''); setSearchedQuery(keyword); setResults(null)
    try {
      const response = await fetch(`/api/foods?${new URLSearchParams({ q: keyword, offset: String(offset), limit: String(PAGE_SIZE) })}`, { signal: controller.signal })
      if (!response.ok) throw new Error()
      const data: SearchData = await response.json()
      if (!controller.signal.aborted) setResults(data)
    } catch {
      if (!controller.signal.aborted) setSearchError('식품 정보를 불러오지 못했어요. 연결 상태를 확인하고 다시 검색해주세요.')
    } finally {
      if (!controller.signal.aborted) setSearching(false)
    }
  }

  function changeEntries(next: Entry[]) {
    calculationController.current?.abort()
    setSaved(false); setEntries(next); setCalculation(null); setCalculationError(''); setCalculating(false)
  }

  // 기본 섭취량: 고를 수 있는 양 중 첫 번째(라면이면 1개, 큰 포장이면 1회 참고량, 정보가 없으면 100g).
  function addFood(food: Food, grams = String(portionOptions(food)[0].grams)) {
    if (entries.some(e => e.food.food_code === food.food_code)) return false
    if (entries.length >= 100) { setCalculationError('한 번에 100개 음식까지 담을 수 있어요.'); return false }
    changeEntries([...entries, { food, grams }]); return true
  }

  // 계산이 끝나면 결과 제목으로 이동하고 포커스를 옮긴다(결과가 아래에 있어 안 보이던 문제, 2026-11-17).
  // '동작 줄이기' 설정이면 부드러운 스크롤 없이 바로 이동한다.
  const showResult = useRef(false)
  // 휴대폰처럼 한 줄 화면에서는 '나의 한 끼'가 검색 결과 아래 멀리 있다. 그 칸이 안 보일 때만 아래 띠를 보여 준다(2026-12-08).
  const mealPanel = useRef<HTMLElement>(null)
  const [mealInView, setMealInView] = useState(true)
  useEffect(() => {
    const panel = mealPanel.current
    if (!panel || typeof IntersectionObserver === 'undefined') return
    const observer = new IntersectionObserver(([entry]) => setMealInView(entry.isIntersecting), { threshold: 0.15 })
    observer.observe(panel)
    return () => observer.disconnect()
  }, [view])
  function goToMeal() {
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    mealPanel.current?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' })
    document.getElementById('meal-title')?.focus({ preventScroll: true })
  }
  useEffect(() => {
    if (!calculation || !showResult.current) return
    showResult.current = false
    const heading = document.getElementById('analysis-title')
    if (!heading) return
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    heading.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' })
    heading.focus({ preventScroll: true })
  }, [calculation, saved])

  async function calculate(): Promise<Calculation | null> {
    if (!entries.length) return null
    if (entries.some(e => !e.grams.trim() || !Number.isFinite(Number(e.grams)) || Number(e.grams) < 0)) {
      setCalculationError('섭취량은 0 이상의 숫자로 입력해주세요.'); return null
    }
    calculationController.current?.abort()
    const controller = new AbortController()
    calculationController.current = controller
    setCalculating(true); setCalculationError(''); setCalculation(null)
    try {
      const response = await fetch('/api/meals/calculate', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
        body: JSON.stringify({ entries: entries.map(e => ({ food_code: e.food.food_code, intake_g: Number(e.grams) })) }),
      })
      if (!response.ok) throw new Error()
      const data: Calculation = await response.json()
      if (!controller.signal.aborted) { setCalculation(data); showResult.current = true; return data }
    } catch {
      if (!controller.signal.aborted) setCalculationError('계산을 완료하지 못했어요. 입력과 연결 상태를 확인한 뒤 다시 시도해주세요.')
    } finally {
      if (!controller.signal.aborted) setCalculating(false)
    }
    return null
  }

  // 버튼 하나로 기록(2026-12-08 B): 계산 결과가 없으면 먼저 서버에서 계산하고, 그 결과를 고른 날짜·끼니로 저장한다.
  // 예전: 추가 → '영양 합계 계산' → 맨 아래 날짜·끼니 → '식사 기록에 추가'(버튼 3번).
  async function saveMeal() {
    if (!entries.length || saved || !mealDate || mealDate > today()) return
    const result = calculation ?? await calculate()
    if (!result) return
    setData({ ...data, records: [...data.records, { id: crypto.randomUUID(), date: mealDate, kind: mealKind, calculation: result }] })
    setSaved(true); showResult.current = true
  }
  const mealWhen = `${dayLabel(mealDate)} ${mealKind}`

  function submit(event: FormEvent) { event.preventDefault(); void search(query) }
  const hasMissing = calculation && Object.values(calculation.totals).some(n => n.status !== 'complete')
  const step = calculation ? 2 : entries.length ? 1 : 0
  // 담은 음식 미리보기(화면용 대략값). 열량 정보가 없는 음식은 0으로 더하지 않고 따로 센다.
  const known = entries.filter(e => typeof e.food.per_100g?.energy === 'number' && Number(e.grams) >= 0)
  const previewKcal = known.reduce((sum, e) => sum + e.food.per_100g!.energy! * Number(e.grams) / 100, 0)
  const unknownKcal = entries.length - known.length
  const date = new Intl.DateTimeFormat('ko-KR', { month: 'long', day: 'numeric', weekday: 'long', timeZone: 'Asia/Seoul' }).format(new Date())

  return <div className={`app-shell ${menuOpen?'menu-expanded':''}`}>
    <aside className="sidebar journal-rail">
      <button className="rail-logo" aria-label="NourishOn 소개 화면으로 이동" onClick={()=>{setMenuOpen(false);window.location.hash='intro'}}><img src="/brand/nourishon-mark.png" alt=""/></button>
      <button ref={menuToggle} className="menu-toggle rail-menu-toggle" aria-label="왼쪽 메뉴 펼치기" aria-expanded={menuOpen} aria-controls="workspace-navigation" onClick={()=>setMenuOpen(open=>!open)}>{menuOpen?<X size={23}/>:<Menu size={23}/>}</button>
      <nav id="workspace-navigation" aria-label="주 메뉴">
        {([['dashboard','영양 대시보드',ChartColumn],['meal','식사 분석',Utensils],['history','기록과 분석',CalendarDays],['insights','생활 개선',TrendingUp],['exercise','운동 계획',Activity],['assistant','건강 비서',MessageCircle],['profile','내 몸과 목표',UserRound]] as const).map(([key,label,Icon])=><button key={key} className={`nav-item ${view===key?'active':''}`} aria-label={label} title={label} aria-current={view===key?'page':undefined} onClick={()=>{setView(key);setMenuOpen(false)}}><Icon size={23}/><span>{{dashboard:'오늘',meal:'식사 기록',history:'기록 관리',insights:'분석',exercise:'운동',assistant:'건강 비서',profile:'내 정보'}[key]}</span></button>)}
      </nav>
      <button className="rail-settings" aria-label="계정 설정" title="계정 설정" onClick={()=>{const el=document.getElementById('account-tools') as HTMLDetailsElement|null;if(el){el.open=!el.open;el.querySelector('summary')?.focus()}}}><Settings size={22}/></button>
    </aside>
    <nav className="mobile-bottom-nav" aria-label="빠른 메뉴">{([['dashboard','오늘','영양 대시보드',ChartColumn],['meal','식사','식사 분석',Utensils],['history','기록','기록과 분석',CalendarDays],['exercise','운동','운동 계획',Activity]] as const).map(([key,label,accessible,Icon])=><button key={key} aria-label={accessible} aria-current={view===key?'page':undefined} onClick={()=>{setView(key);setMenuOpen(false);window.scrollTo(0,0)}}><Icon size={20}/><span>{label}</span></button>)}</nav>
    <main id="main">
      <header className="journal-topbar"><button className="journal-wordmark" aria-label="NourishOn 메인 화면으로 이동" onClick={()=>{setMenuOpen(false);setView('dashboard');window.scrollTo(0,0)}}>NourishOn</button><div className="journal-product">영양 분석 저널 <span>Nutrition Analysis Journal</span></div><button className="record-primary" onClick={()=>setView('meal')}><Plus size={18}/> 식사 기록</button>
      <button className="menu-toggle top-menu-toggle" aria-label="상단 메뉴 펼치기" aria-expanded={menuOpen} aria-controls="workspace-navigation" onClick={()=>setMenuOpen(open=>!open)}>{menuOpen?<X size={22}/>:<Menu size={22}/>}</button>
      <details className="profile-tools"><summary aria-label="기록 설정 열기"><SlidersHorizontal size={18}/><span>기록 설정</span><ChevronDown size={14}/></summary><div className="profile-popup"><div className="personal-profile-intro"><strong>내 정보와 기록 설정</strong><p>신체 정보·인바디·목표를 한곳에서 관리하세요.</p><button className="personal-profile-link" onClick={()=>{setView('profile');const panel=document.querySelector('details.profile-tools') as HTMLDetailsElement|null;if(panel)panel.open=false}}>내 정보 수정 <ArrowUpRight size={16}/></button>{profiles.length>1&&<small>현재 기록: {profiles.find(p=>p.id===activeId)?.nickname}</small>}</div><details className="advanced-profiles"><summary>프로필 전환·추가</summary>
       <section className="profile-switcher" aria-label="사용자 프로필 관리"><label>사용 중인 프로필<select aria-label="사용 중인 프로필" value={activeId} onChange={e=>select(e.target.value)}>{profiles.map(p=><option key={p.id} value={p.id}>{p.nickname}</option>)}</select></label><form onSubmit={async e=>{e.preventDefault();await register(nickname);setNickname('')}}><label className="sr-only" htmlFor="nickname">새 프로필 별칭</label><input id="nickname" value={nickname} onChange={e=>setNickname(e.target.value)} placeholder="새 프로필 별칭" maxLength={20} required/><button type="submit">프로필 등록</button></form><small>{session.user?'이 계정에 속한 프로필·측정·식사 기록을 구분합니다.':'로컬 프로필은 로그인이나 접근 제한 기능이 아닙니다.'}</small></section></details>
       {!session.user&&<div className="storage-panel"><label><input type="checkbox" checked={persist} onChange={e=>setPersist(e.target.checked)}/> 이 브라우저에 프로필·식사·운동 기록 보관</label><p>선택한 모든 로컬 기록이 암호화되지 않은 브라우저 저장소에 남습니다. 공용 기기에서는 사용하지 마세요. 서버에 자동 업로드하지 않습니다.</p></div>}
      </div></details></header>
      <div className="page-content">
      {health.status==='error'&&<div className="connection-banner" role="alert"><CircleAlert size={18} aria-hidden="true"/><span><strong>서버에 연결하지 못했습니다.</strong> 무료 서버가 잠들어 있었다면 깨어나는 데 1~2분 걸릴 수 있어요. 연결되기 전에는 로그인·저장·음식 검색을 쓸 수 없습니다.</span><button type="button" onClick={()=>window.location.reload()}>다시 연결</button></div>}
      {!session.user&&storageError&&<div className="save-error" role="alert">{storageError}</div>}
      {session.user&&<div className={`save-indicator ${storageError?'save-error':''}`} role="status">{serverProfiles.saving?"기록 저장 중…":serverProfiles.loading?"기록 불러오는 중…":storageError?storageError:"계정 기록 · 저장 완료"}{storageError&&<button disabled={serverProfiles.saving>0} onClick={()=>{if(window.confirm("현재 화면의 임시 변경을 버리고 저장된 기록을 다시 불러올까요?"))void serverProfiles.reload()}}>서버 기록 다시 불러오기</button>}</div>}
      {view==='dashboard'&&<Suspense fallback={<p role="status">영양 대시보드 불러오는 중…</p>}><Dashboard data={data} onView={(v,day)=>{if(day)setHistoryDay(day);setView(v==='activity'?'exercise':v);if(v==='activity')requestAnimationFrame(()=>{const heading=document.getElementById('activity-log-title');heading?.scrollIntoView({block:'start'});heading?.focus({preventScroll:true})})}} onMeal={kind=>{setMealKind(kind);setMealDate(today());setSaved(false);setView('meal')}}/></Suspense>}
      {view==='exercise'&&<Exercise key={activeId} data={data} onChange={setData} session={session} profileId={activeId}/>}
      {view==='assistant'&&<Assistant key={activeId} session={session} profileId={activeId}/>}
      {view==='profile'&&<Profile key={activeId} data={data} onChange={setData}/>}
      {view==='history'&&<History key={`${activeId}-${historyDay}`} initialDay={historyDay} data={data} onChange={setData}/>}
      {view==='insights'&&<Insights key={activeId} data={data} onView={setView} onAddFood={food=>{addFood(food);setView('meal');window.scrollTo(0,0)}}/>}
      {view==='meal'&&<><section className="hero" aria-labelledby="page-title">
        <div>
          <h1 id="page-title">식사 기록과 영양 계산</h1>
          <p>먹은 음식을 찾아 담고 양을 고르면, 한 끼에 담긴 영양을 계산해 드려요.</p>
          <div className={`connection ${health.status}`} role="status">
            <span className="status-dot" />{health.status === 'ok' ? `${format(health.count!)}개 식품 정보와 연결됐어요` : health.status === 'loading' ? '식품 정보를 연결하고 있어요' : '식품 정보 연결을 확인해주세요'}
            {health.status === 'error' && <button onClick={() => setConnectionAttempt(n => n + 1)}>다시 연결</button>}
          </div>
        </div>
      </section>

      <ol className="steps" aria-label="기록 순서">{['음식 찾기', '먹은 양 고르기', '영양 확인'].map((label, i) => <li key={label} className={i === step ? 'current' : i < step ? 'done' : ''} aria-current={i === step ? 'step' : undefined}><b>{i < step ? <Check size={12} /> : i + 1}</b> {label}{i < 2 && <ChevronRight size={15} aria-hidden="true" />}</li>)}</ol>

      <div className="workspace">
        <section className="panel search-panel" aria-labelledby="search-title">
          <div className="panel-title"><div className="section-icon"><Search size={19} /></div><h2 id="search-title">어떤 음식을 드셨나요?</h2></div>
          <form className="search-form" onSubmit={submit}>
            <Search size={20} aria-hidden="true" /><input aria-label="음식 이름" placeholder="음식 이름을 검색해보세요" value={query} onChange={e => setQuery(e.target.value)} maxLength={100} />
            <button type="submit" disabled={searching}>{searching ? <LoaderCircle className="spin" size={18} /> : '검색'}</button>
          </form>
          <div className="suggestions"><span>검색어 예시</span>{['두부', '현미밥', '닭가슴살', '사과'].map(term => <button key={term} onClick={() => { setQuery(term); void search(term) }}>{term}<ArrowUpRight size={12} /></button>)}</div>
          <div className="results-area" aria-live="polite" aria-busy={searching}>
            {searchError && <div className="error-box" role="alert"><CircleAlert size={18} /><span>{searchError}</span></div>}
            {searching ? <div className="empty-state"><LoaderCircle className="spin" size={30} /><h3>음식을 찾고 있어요</h3><p>잠시만 기다려주세요.</p></div>
              : results ? <>
                <div className="results-heading"><span><strong>‘{searchedQuery}’</strong> 검색 결과 <b>{format(results.total)}</b></span><span>이름을 누르면 성분을 볼 수 있어요</span></div>
                {results.items.length ? <ul className="food-list">{results.items.map(food => {
                  const added = entries.some(e => e.food.food_code === food.food_code)
                  // 2026-12-08: 출처·코드 대신 종류 꼬리표와 100g당 열량을 보여 같은 이름을 구분한다. 이름을 누르면 상세 팝업.
                  return <li key={food.food_code} className="food-row">
                    <div className="food-info"><button className="food-name-button" aria-haspopup="dialog" aria-label={`${readName(food)} 자세히 보기`} onClick={() => setDetail(food)}><strong>{food.food_name}</strong></button>
                      {(food.kind || food.category) && <span className="food-meta">{food.kind && <span className={`food-kind ${food.kind}`}>{kindLabel(food)}</span>}{companyText(food) ? <span className="food-company">{companyText(food)}</span> : food.category && <span className="food-category">{food.category}</span>}{weightText(food) && <span className="food-weight">중량 {weightText(food)}</span>}</span>}</div>
                    {(() => { const main = mainPortion(food)
                      return main ? <span className="food-kcal">{formatAmount(main.kcal, 'kcal')} kcal<small>{main.label}</small><small>100g당 {perHundredText(food, 'energy', 'kcal')}</small></span>
                        : <span className="food-kcal">{perHundredText(food, 'energy', 'kcal')}<small>100g당</small></span> })()}<button className={`add-button ${added ? 'added' : ''}`} disabled={added} onClick={() => addFood(food)} aria-label={`${readName(food)} ${added ? '담김' : '추가'}`}>{added ? <Check size={16} /> : <Plus size={17} />}<span>{added ? '담김' : '추가'}</span></button></li>
                })}</ul> : <div className="empty-state"><Search size={30} /><h3>검색된 음식이 없어요</h3><p>다른 이름이나 더 짧은 검색어로 찾아보세요.</p></div>}
                {results.total > PAGE_SIZE && <div className="pagination"><button aria-label="이전 페이지" disabled={!results.offset} onClick={() => void search(searchedQuery, Math.max(0, results.offset - PAGE_SIZE))}><ArrowLeft size={16} /></button><span>{Math.floor(results.offset / PAGE_SIZE) + 1} <i>/</i> {Math.ceil(results.total / PAGE_SIZE)}</span><button aria-label="다음 페이지" disabled={results.offset + PAGE_SIZE >= results.total} onClick={() => void search(searchedQuery, results.offset + PAGE_SIZE)}><ArrowRight size={16} /></button></div>}
              </> : !searchError && <div className="empty-state initial"><div className="empty-icon"><Salad size={34} strokeWidth={1.4} /></div><h3>오늘 먹은 음식을 찾아보세요</h3><p>음식을 검색하고 <b>추가</b>를 누르면<br />‘나의 한 끼’에서 먹은 양을 고를 수 있어요.</p></div>}
          </div>
          <div className="panel-footnote"><ShieldCheck size={15} /> 식약처 공공 식품 데이터 · 1개·1회·g으로 양을 골라요</div>
        </section>

        <section ref={mealPanel} className="panel meal-panel" aria-labelledby="meal-title">
          <div className="meal-header"><div><h2 id="meal-title" tabIndex={-1}>나의 한 끼 <span>{entries.length}</span></h2></div><span className="meal-header-icon"><Utensils size={22} /></span></div>
          <p className="meal-description">먹은 양을 개수로 고르거나 g으로 직접 적어 주세요.</p>
          <fieldset className="meal-when">
            <legend>언제 드셨나요?</legend>
            <div className="meal-when-days">
              {[[today(), '오늘'], [yesterday(), '어제']].map(([value, label]) => <button key={label} type="button" aria-pressed={mealDate === value} className={mealDate === value ? 'chosen' : ''} onClick={() => { setMealDate(value); setSaved(false) }}>{label}</button>)}
              <label><span className="sr-only">식사 날짜</span><input type="date" aria-label="식사 날짜" max={today()} value={mealDate} onChange={e => { setMealDate(e.target.value); setSaved(false) }} /></label>
            </div>
            <div className="meal-when-kinds" role="radiogroup" aria-label="식사 구분">
              {MEAL_KINDS.map(kind => <button key={kind} type="button" role="radio" aria-checked={mealKind === kind} className={mealKind === kind ? 'chosen' : ''} onClick={() => { setMealKind(kind); setSaved(false) }}>{kind}</button>)}
            </div>
          </fieldset>
          {entries.length ? <ul className="entries">{entries.map(entry => <li key={entry.food.food_code}>
            <div className="entry-title"><strong>{entry.food.food_name}</strong><button className="remove-button" aria-label={`${entry.food.food_name} 삭제`} onClick={() => changeEntries(entries.filter(e => e.food.food_code !== entry.food.food_code))}><Trash2 size={16} /></button></div>
            {/* 2026-12-08: '1개·1회·100g'을 누르거나 g을 직접 적는다(큰 포장을 덜어 먹을 때). 저장은 그대로 g. */}
            <div className="portion-chips" role="group" aria-label={`${entry.food.food_name} 양 고르기`}>
              {/* 칩 줄이기(2026-12-08): 기본 단위만 ½·1·2, 나머지 단위는 1만. 큰 포장 '1개'는 덜어 먹으므로 칩을 두지 않는다. */}
              {portionOptions(entry.food).flatMap((portion, index) => (portion.key === 'hundred' ? [1] : portion.key === 'package' && !isSinglePackage(entry.food) ? [] : index === 0 ? [0.5, 1, 2] : [1]).map(times => ({ portion, times })))
                .map(({ portion, times }) => { const grams = String(Math.round(portion.grams * times * 10) / 10)
                  const label = portion.key === 'hundred' ? '100g' : `${times === 0.5 ? '½' : times}${portion.unit}`
                  return <button key={`${portion.key}-${times}`} type="button" aria-pressed={entry.grams === grams} className={entry.grams === grams ? 'chosen' : ''}
                    title={`${grams}g`} onClick={() => changeEntries(entries.map(e => e.food.food_code === entry.food.food_code ? { ...e, grams } : e))}>{label}{portion.key !== 'hundred' && <small>{formatAmount(Number(grams), 'g')}g</small>}</button> })}
            </div>
            <label className="amount-label"><span>직접 입력</span><span className="amount-input"><input type="number" min="0" step="any" inputMode="decimal" aria-label={`${entry.food.food_name} 섭취량`} value={entry.grams} onChange={event => changeEntries(entries.map(e => e.food.food_code === entry.food.food_code ? { ...e, grams: event.target.value } : e))} /><span>g</span></span></label>
            {typeof entry.food.per_100g?.energy === 'number' && Number(entry.grams) > 0 && <p className="portion-estimate">약 {formatAmount(entry.food.per_100g.energy * Number(entry.grams) / 100, 'kcal')} kcal · 정확한 합계는 아래 계산에서</p>}
          </li>)}</ul> : <div className="empty-meal"><span><Plus size={24} /></span><strong>아직 담은 음식이 없어요</strong><p>검색 결과에서 음식을 추가해주세요.</p></div>}
          {calculationError && <p className="inline-error" role="alert">{calculationError}</p>}
          <button className="calculate-button" disabled={!entries.length || calculating || saved || !mealDate || mealDate > today()} onClick={() => void saveMeal()}>{calculating ? <><LoaderCircle size={18} className="spin" /> 계산 중</> : saved ? <><Check size={18} /> {mealWhen}에 기록했어요</> : <>{mealWhen}으로 기록하기 <ArrowRight size={18} /></>}</button>
          <button type="button" className="secondary-button meal-preview-button" disabled={!entries.length || calculating} onClick={() => void calculate()}>영양 합계 계산</button>
          <div className="privacy-note"><ShieldCheck size={14} /> ‘영양 합계 계산’은 저장하지 않고 결과만 보여 줘요.</div>
        </section>
      </div>
      {entries.length > 0 && !mealInView && <button type="button" className="meal-dock" onClick={goToMeal} aria-label={`담은 음식 ${entries.length}개, 먹은 양 고르러 가기`}>
        <Utensils size={18} aria-hidden="true" /><span>담은 음식 <b>{entries.length}개</b>{known.length > 0 && <> · 약 {formatAmount(previewKcal, 'kcal')} kcal</>}{unknownKcal > 0 && <small> (열량 정보 없음 {unknownKcal}개)</small>}</span><span className="meal-dock-go">양 고르기 <ChevronRight size={16} aria-hidden="true" /></span>
      </button>}

      <section className="analysis-section" aria-labelledby="analysis-title" aria-live="polite">
        <div className="analysis-heading"><div><h2 id="analysis-title" tabIndex={-1}>한 끼에 담긴 영양</h2></div><span><CircleHelp size={15} /> 목표량 대비 평가가 아닌 섭취량 계산이에요.</span></div>
        {!calculation && <p className="analysis-placeholder">음식을 담고 기록하거나 ‘영양 합계 계산’을 누르면 여기에 결과가 나타나요.</p>}
        {saved && calculation && <div className="saved-banner" role="status"><Check size={17} /><span>{mealWhen}에 기록했어요.</span><button type="button" onClick={() => { setHistoryDay(mealDate); setView('history') }}>기록 관리에서 보기</button></div>}
        {hasMissing && <div className="missing-banner"><CircleAlert size={17} /><span>일부 성분 정보가 없어요. 누락된 값은 0으로 채우지 않고, 확인된 값만 합산했어요.</span></div>}
        {calculation && <div className="nutrient-grid">{nutrientLabels.map(([key, label]) => {
          const nutrient = calculation?.totals[key]
          return <article key={key} className={`nutrient-card ${key === 'energy' ? 'energy-card' : ''}`}>
            <div className="nutrient-label">{key === 'energy' && <Flame size={15} />}{label}</div>
            <div className={`nutrient-value ${nutrient?.known_total === null ? 'unknown' : ''}`}>{!nutrient ? '—' : nutrient.known_total === null ? '정보 없음' : <>{formatAmount(nutrient.known_total, nutrient.unit)} <small>{nutrient.unit}</small></>}</div>
            <span className="nutrient-note">{!nutrient ? '' : nutrient.status === 'missing' ? `누락 ${nutrient.missing_count}개` : nutrient.status === 'partial' ? `확인된 값의 합계 · 누락 ${nutrient.missing_count}개` : '입력한 섭취량 기준'}</span>
          </article>
        })}</div>}
      </section>

      </>}
      </div>
      <footer className="page-footer"><span><Leaf size={15} /> NourishOn · 나를 위한 식생활의 시작</span><span>19~64세 일반 성인 대상 · 진단이나 치료 목적이 아닙니다.</span></footer>
      <FoodDetail food={detail} added={!!detail && entries.some(e => e.food.food_code === detail.food_code)} onAdd={(food, grams) => { addFood(food, grams) }} onClose={() => setDetail(null)} />
    </main>
  </div>
}
