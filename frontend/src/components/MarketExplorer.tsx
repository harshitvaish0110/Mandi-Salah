import { Component, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'
import { answerHref, ask, type Advice, type Dashboard } from '../lib/api'
import { findCrop } from '../lib/crops'
import { day, mandiName, num, quintals, rupees, useUi, vehicleName } from '../lib/i18n'
import { weatherSummary } from '../lib/holdWeather'
import { getMine } from '../lib/mine'
import { emptyStart, getMarketPlan, menuRows, sortedChoices, startFromAnswer, startFromSlots,
  type Choice, type MarketPlan, type MarketPoint, type MarketSort, type Start } from '../lib/marketPlan'
import { Note, Plate, Segmented } from './ui'
import ArrivalComparison from './ArrivalComparison'

type ViewState = { marketAdvice?: Advice; marketStart?: Start | null }
type MapRenderer = (points: MarketPoint[], name: (key: string) => string, open: (key: string) => void) => ReactNode
const filterKeys = ['q','sort','radius','budget','age','class','buyer']
const sortKeys: MarketSort[] = ['recommended','distance','price','net','fare','name']
const sortLabels = { en: ['Recommended for my load','Nearest first','Highest price per quintal','Highest take-home','Lowest transport bill','Mandi name'],
  hi: ['मेरे माल के लिए सुझाव','सबसे पास','सबसे अधिक भाव प्रति क्विंटल','पूरे माल पर सबसे ज़्यादा हाथ में','सबसे कम भाड़ा','मंडी का नाम'] }

// Older phones may have WebGL disabled. Keep the same filters available in the list.
class MapFallback extends Component<{ children: ReactNode; fallback: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() { return this.state.failed ? this.props.fallback : this.props.children }
}

function defaultStart(state: ViewState | null, crop: string): Start | null {
  if (state && 'marketStart' in state) return state.marketStart ?? null
  if (state?.marketAdvice?.facts.crop === crop) return startFromAnswer(state.marketAdvice)
  const mine = getMine()
  if (!mine) return null
  const s = startFromSlots(mine.slots, mine.lat != null && mine.lon != null ? {lat: mine.lat,lon: mine.lon} : null)
  if (mine.slots.crop !== crop) return { ...s, quantity: '', variety: '', transport_x: null, storage_exposure: null }
  return s
}

export default function MarketExplorer({ data, renderMap }: { data: Dashboard; renderMap: MapRenderer }) {
  const { lang } = useUi()
  const hi = lang === 'hi'
  const tr = (en: string, hindi: string) => hi ? hindi : en
  const location = useLocation()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const state = location.state as ViewState | null
  const crop = data.crop
  const startKey = useMemo(() => JSON.stringify(defaultStart(state, crop)), [state, crop])
  const start = useMemo<Start | null>(() => JSON.parse(startKey), [startKey])
  const [draft, setDraft] = useState<Start>(() => start || { ...emptyStart })
  const [edit, setEdit] = useState(false)
  const [gps, setGps] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [openingPlan, setOpeningPlan] = useState(false)
  const [openError, setOpenError] = useState(false)
  const [response, setResponse] = useState<{ key: string; plan?: MarketPlan; error?: boolean }>()
  const requestKey = JSON.stringify([crop,start,attempt])
  const locRequest = useRef(0)
  useEffect(() => {
    if (!start) return
    const controller = new AbortController()
    getMarketPlan(crop,start,controller.signal)
      .then(plan => { if (!controller.signal.aborted) setResponse({ key: requestKey, plan }) })
      .catch(() => { if (!controller.signal.aborted) setResponse({ key: requestKey, error: true }) })
    return () => controller.abort()
  }, [requestKey, start, crop])
  useEffect(() => () => { locRequest.current++ }, [])
  const plan = start && response?.key === requestKey ? response.plan : undefined
  const failed = start && response?.key === requestKey && response.error
  const f = plan?.facts
  const pending = !!start && !plan
  const rows = useMemo(() => menuRows(data, plan), [data,plan])
  const names = plan?.names_hi || data.names_hi
  const name = (market: string) => mandiName(market,lang,names)

  async function openFullPlan() {
    if (!start || !start.quantity || openingPlan) return
    setOpeningPlan(true)
    setOpenError(false)
    try {
      const result = await ask({ slots: { crop, district:start.district||null, village:start.village||null,
        quantity:Number(start.quantity), unit:start.unit, variety:start.variety||null, vehicle:start.vehicle||null,
        transport_x:start.transport_x, storage_exposure:start.storage_exposure }, lat:start.lat, lon:start.lon, lang })
      if (result.status === 'need_more') { editStart(); return }
      navigate(answerHref(result), { state: result })
    } catch {
      setOpenError(true)
    } finally {
      setOpeningPlan(false)
    }
  }

  function filter(name: string, value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(name,value)
    else next.delete(name)
    setParams(next,{replace:true,state: {marketStart:start}})
  }
  function apply(next: Start | null) {
    const query = new URLSearchParams(params)
    if (!next) for (const k of ['radius','budget','buyer','sort','class']) query.delete(k)
    setParams(query,{state:{marketStart:next}})
    setEdit(false); setGps('')
    locRequest.current++
  }
  function submit(e: FormEvent) {
    e.preventDefault()
    if (draft.lat == null && !draft.village.trim() && !draft.district.trim()) {
      setGps(tr('Enter a village or district, or use GPS.','गाँव या ज़िला भरें, या GPS चुनें।')); return
    }
    apply(draft)
  }
  function locate() {
    const seq = ++locRequest.current
    if (!navigator.geolocation) {setGps(tr('Enter your village or district below.','नीचे गाँव या ज़िला भरें।'));return}
    setGps(tr('Getting location…','जगह ढूँढ रहे हैं…'))
    navigator.geolocation.getCurrentPosition(p=>{
      if(seq!==locRequest.current)return
      setDraft(s=>({...s,village:'',district:'',lat:p.coords.latitude,lon:p.coords.longitude}));setGps('')
    },()=>{if(seq===locRequest.current)setGps(tr('GPS unavailable. Enter a village or district.','GPS नहीं मिला। गाँव या ज़िला भरें।'))},{timeout:10000})
  }
  function patch(values: Partial<Start>) { setDraft(s=>({...s,...values})) }
  function editStart() { setDraft(start||{...emptyStart});setEdit(true);setGps('') }

  const requested = params.get('sort') as MarketSort
  const sorts = sortKeys.filter(k => k==='name'||k==='price'||(k==='distance'&&!!start)||!!f)
  const sort:MarketSort = sorts.includes(requested) ? requested : f ? 'recommended' : start ? 'distance' : 'name'
  const search=(params.get('q')||'').trim().toLocaleLowerCase()
  const radius=params.get('radius')||'', budget=params.get('budget')||'', age=params.get('age')||''
  const cls=params.get('class')||'', buyer=params.get('buyer')||''
  const classes = [...new Set(rows.flatMap(r=>Object.keys(r.classes??{})))].sort()
  const className = (v:string) => v.split('|').filter(Boolean).join(' · ') || tr('Unspecified class','किस्म या ग्रेड नहीं बताया')
  const reportDay = plan?.today||data.today
  const matches=sortedChoices(rows.flatMap(r=>{
    if (search && ![r.market,name(r.market),r.district].join(' ').toLocaleLowerCase().includes(search))return []
    if (radius && (r.distance==null || r.distance>Number(radius)))return []
    if (budget && (r.transport==null || r.transport>Number(budget)))return []
    if (buyer && r.buyer!==buyer)return []
    if (age && (!r.date || (Date.parse(reportDay)-Date.parse(r.date))/86400000>Number(age)))return []
    if (cls && !Object.hasOwn(r.classes||{},cls))return []
    if (!r.official && start?.variety && f?.variety_found===false)return []
    return [cls ? {...r,price:r.classes![cls]} : r]
  }),sort,lang)
  const layoutMap=params.get('layout')==='map'
  const layoutLink=(isMap:boolean)=>{const q=new URLSearchParams(params);q.set('view','markets');if(isMap)q.set('layout','map');else q.delete('layout');return '/dashboard?'+q}
  const details=(r:Choice)=>r.official?'/schemes?'+new URLSearchParams({crop,...(start?.district?{district:start.district}:{})}):
    '/mandi/'+encodeURIComponent(r.market)+'?'+new URLSearchParams({crop,fromView:'markets',fromSearch:params.get('q')||'',fromLayout:layoutMap?'map':'list',...(f?.qty_qtl?{qty:String(f.qty_qtl)}:{})})
  const returnState={returnSearch:params.toString(),returnStart:start}
  const setField=(key:string,label:string,type:'text'|'number',val:string,fn:(v:string)=>void)=><label className="grid min-w-0 content-start gap-1 text-sm font-bold">{label}
    <input className="field" type={type} value={val} min={type==='number'?'0':undefined} step="any" onChange={e=>fn(e.target.value)} aria-label={label} name={key}/></label>
  const follow = new URLSearchParams({ follow: crop })
  if (start?.district) follow.set('district',start.district)
  if (start?.variety) follow.set('variety',start.variety)
  const evaluated=f?.options?.length||0
  const verdict=f?.hold_weather?.effect==='conditional' || f?.hold_weather?.effect==='sell'
    ? weatherSummary(f.hold_weather, lang)
    : f?.action==='hold'||f?.action==='store'
    ? tr(`The engine suggests ${f.action==='store'?'storing':'waiting'} for ${f.hold_days} days.`,`${f.hold_days} दिन ${f.action==='store'?'भंडारण':'रुकने'} का सुझाव है।`)
    : f?.action==='sell_msp'?tr('The engine suggests government procurement. Confirm registration, quality and centre availability before travel.','सरकारी ख़रीद का सुझाव है। जाने से पहले पंजीकरण, गुणवत्ता और केंद्र जाँचें।')
    : null
  return <section className="panel mt-5 min-w-0 p-4 sm:p-5" aria-labelledby="explore-title">
    <header className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="h-sec" id="explore-title">{start?tr('Options near you','आपके पास के विकल्प'):tr('Browse mandi prices','मंडी भाव देखें')}</h2>
    <p>{start ? [start.lat!=null?'GPS':plan?.origin.label||[start.village,start.district].filter(Boolean).join(', '),
      start.quantity && (f?.qty_qtl ? quintals(f.qty_qtl)+' '+tr('quintals','क्विंटल') : start.quantity+' '+start.unit)].filter(Boolean).join(' · ')
      : tr('All reporting mandis in Uttar Pradesh','उत्तर प्रदेश में भाव भेजने वाली सभी मंडियाँ')}</p>
    {plan?.origin.how.startsWith('district')&&<p>{tr('Distances start from the approximate district centre.','दूरी ज़िले के अनुमानित केंद्र से है।')}</p>}
    </div><div className="my-2 flex flex-wrap items-center gap-2"><Link className="btn btn-line" to={'/dashboard/saved?'+follow}>{tr('Follow this crop','यह फ़सल सहेजें')}</Link>
    <button type="button" className="btn btn-line" onClick={editStart}>{start?tr('Edit place and load','जगह और माल बदलें'):tr('Use my place and load','मेरी जगह और माल चुनें')}</button></div></header>
    {edit && <form onSubmit={submit} className="mt-4 border-y border-lane py-3">
      <div className="my-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {setField('district',tr('Starting district','शुरुआती ज़िला'),'text',draft.district,v=>{locRequest.current++;patch({district:v,lat:undefined,lon:undefined})})}
        {setField('village',tr('Village (optional)','गाँव (वैकल्पिक)'),'text',draft.village,v=>{locRequest.current++;patch({village:v,lat:undefined,lon:undefined})})}
        <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{tr('Load (optional)','मात्रा (वैकल्पिक)')}<input className="field" type="number" min="0.001" max="10000" step="any" value={draft.quantity} onChange={e=>patch({quantity:e.target.value})}/></label>
        <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{tr('Unit','इकाई')}<select className="field" value={draft.unit} onChange={e=>patch({unit:e.target.value})}>{[['qtl','Quintal','क्विंटल'],['kg','kg','किलो'],['tonne','Tonne','टन'],['bag','50 kg bag','50 किलो बोरी']].map(([v,en,h])=><option key={v} value={v}>{tr(en,h)}</option>)}</select></label>
        <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{tr('Vehicle','गाड़ी')}<select className="field" value={draft.vehicle} onChange={e=>patch({vehicle:e.target.value,transport_x:null})}><option value="">{tr('Lowest estimated fare','सबसे कम अनुमानित भाड़ा')}</option>{['tractor_trolley','pickup','truck'].map(v=><option key={v} value={v}>{vehicleName(v,lang)}</option>)}</select></label>
        <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{tr('Crop variety','फ़सल की किस्म')}<select className="field" value={draft.variety} onChange={e=>patch({variety:e.target.value})}><option value="">{tr('Any reported variety','सभी दर्ज किस्में')}</option>{findCrop(crop)?.varieties.map(v=><option key={v.key} value={v.key}>{v[lang]}</option>)}</select></label>
      </div>
      <div className="my-2 flex flex-wrap items-center gap-2"><button type="button" className="btn btn-line" onClick={locate}>{draft.lat!=null?tr('GPS selected','GPS चुना गया'):tr('Use GPS','GPS लें')}</button>
        <button className="btn btn-primary" type="submit">{tr('Find nearby options','पास के विकल्प देखें')}</button>
        <button type="button" className="btn btn-line" onClick={()=>{locRequest.current++;setEdit(false)}}>{tr('Cancel','रद्द करें')}</button>
        {start && <button className="btn btn-line" type="button" onClick={()=>apply(null)}>{tr('Browse all UP','पूरा उत्तर प्रदेश देखें')}</button>}</div>
      {gps && <p role="status">{gps}</p>}
    </form>}
    <div className="my-4 grid gap-3 sm:grid-cols-2"><label className="grid min-w-0 content-start gap-1 text-sm font-bold">{tr('Sort by','क्रम चुनें')}<select className="field" value={sort} onChange={e=>filter('sort',e.target.value)}>{sorts.map(k=><option key={k} value={k}>{sortLabels[lang][sortKeys.indexOf(k)]}</option>)}</select></label>
      <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{tr('Search by mandi or district','मंडी या ज़िला खोजें')}<input className="field" type="search" value={params.get('q')||''} onChange={e=>filter('q',e.target.value)} /></label></div>
    <details className="border-y border-lane py-1"><summary className="min-h-11 cursor-pointer content-center font-bold">{tr('Filters','फ़िल्टर')} {filterKeys.filter(k=>k!=='sort'&&k!=='q'&&params.get(k)).length||''}</summary>
      <div className="my-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{tr('Road limit (km)','सड़क दूरी की सीमा (किमी)')}<input className="field" disabled={!start} type="number" min="0" value={radius} onChange={e=>filter('radius',e.target.value)}/></label>
        <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{tr('Transport budget (₹)','भाड़े का बजट (₹)')}<input className="field" disabled={!start?.quantity} type="number" min="0" value={budget} onChange={e=>filter('budget',e.target.value)}/></label>
        <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{tr('Price report age','भाव कितना पुराना है')}<select className="field" value={age} onChange={e=>filter('age',e.target.value)}><option value="">{tr('Any in this period','इस अवधि के सभी')}</option>{[0,1,3,7].map(n=><option key={n} value={n}>{n===0?tr('Today','आज'):tr(`Up to ${n} days`,`${n} दिन तक`)}</option>)}</select></label>
        {(classes.length > 0 || cls) && <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{tr('Reported variety and grade','दर्ज किस्म और ग्रेड')}<select className="field" value={cls} onChange={e=>filter('class',e.target.value)}><option value="">{tr('All reported classes','सभी दर्ज वर्ग')}</option>{[...new Set([...classes,...(cls?[cls]:[])])].map(k=><option value={k} key={k}>{className(k)}</option>)}</select></label>}
        <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{tr('Buyer','ख़रीदार')}<select className="field" value={buyer} onChange={e=>filter('buyer',e.target.value)}><option value="">{tr('All available buyers','सभी उपलब्ध खरीदार')}</option><option value="mandi">{tr('Mandi','मंडी')}</option><option value="centre" disabled={!f}>{tr('Government centre','सरकारी केंद्र')}</option></select></label>
      </div><p>{tr('Enter a starting place for distance. Add a load for costs and centre comparisons.','दूरी के लिए जगह बताएँ। खर्च और केंद्र की तुलना के लिए मात्रा दें।')}</p>
    </details>
    {filterKeys.some(k=>k!=='sort'&&params.get(k)) && <div className="my-2 flex flex-wrap items-center gap-2">
      {radius&&<span>≤ {radius} km</span>}{budget&&<span>≤ {rupees(+budget)}</span>}{age&&<span>≤ {age} {tr('days','दिन')}</span>}{cls&&<span>{className(cls)}</span>}{buyer&&<span>{buyer==='centre'?tr('Government centre','सरकारी केंद्र'):tr('Mandi','मंडी')}</span>}
      <button className="btn btn-line" onClick={()=>{const q=new URLSearchParams(params);filterKeys.filter(k=>k!=='sort').forEach(k=>q.delete(k));setParams(q,{replace:true,state:{marketStart:start}})}}>{tr('Reset filters','फ़िल्टर हटाएँ')}</button></div>}
    {pending ? <div role="status">{failed ? <>{tr('Could not compare this starting place. Edit your details or retry.','यहाँ से तुलना नहीं हो सकी। जगह बदलें या फिर कोशिश करें।')} <button className="btn btn-line" onClick={()=>setAttempt(n=>n+1)}>{tr('Try again','फिर कोशिश करें')}</button></> : tr('Calculating nearby options…','पास के विकल्पों का हिसाब हो रहा है…')}</div> : <>
      {plan && <p className="cap my-3">{f ? tr(`${evaluated} comparable mandis evaluated for this load.`,`इस माल के लिए ${evaluated} तुलनीय मंडियों की जाँच हुई।`) :
        tr('Recent prices at up to eight nearby mandis. Add your load to compare take-home.','पास की अधिकतम आठ मंडियों के हाल के भाव। हाथ में आने वाली रकम की तुलना के लिए मात्रा भरें।')}
        {f?.compared && ' '+f.compared[lang]}{f?.assumed && ' · '+tr('Estimated costs','अनुमानित ख़र्च')}
        {f?.variety_found===false && ' · '+tr('Requested variety unavailable nearby. Edit your variety to compare alternatives.','माँगी गई किस्म पास उपलब्ध नहीं है। दूसरे विकल्प देखने के लिए किस्म बदलें।')}</p>}
      {verdict&&<p className="my-3 font-bold">{verdict}</p>}
      {f && <div className="my-2 flex flex-wrap items-center gap-2"><button type="button" className="btn btn-line" disabled={openingPlan} onClick={openFullPlan}>
        {openingPlan ? tr('Opening selling plan…','बिक्री योजना खुल रही है…') : tr('Open full selling plan','पूरी बिक्री योजना देखें')}</button>
        {f.qty_qtl != null && f.qty_qtl > 0 && <span className="cap">{tr('Record each buyer’s quantity, price and your costs in the selling plan.','बिक्री योजना में हर खरीदार से तय मात्रा, भाव और अपना ख़र्च भरें।')}</span>}
        {openError && <p role="alert">{tr('Could not open the selling plan. Try again.','बिक्री योजना नहीं खुली। फिर कोशिश करें।')}</p>}</div>}
      {rows.some(r=>r.advised) && !matches.some(r=>r.advised) && <p className="my-2 font-bold text-caution">{tr('Your original recommendation is outside the selected filters.','पहले सुझाया गया विकल्प चुनी हुई सीमाओं से बाहर है।')}</p>}
      {f?.msp_centre && !f.msp_centre.centre && <p>{tr('No centre location was verified. The estimated MSP comparison uses the mandi trip as a proxy.','केंद्र की जगह की पुष्टि नहीं हुई। MSP के अनुमान में मंडी तक की दूरी ली गई है।')}</p>}
      <Segmented label={tr('Market view type','मंडी देखने का तरीका')} value={layoutMap ? 'map' : 'list'}
        options={[['list',tr('List','सूची')],['map',tr('Map','नक्शा')]]}
        onChange={view => navigate(layoutLink(view === 'map'), {replace:true, state:{marketStart:start}})}
        className="my-3" />

      <p role="status">{num(matches.length)} {tr('matching options','विकल्प मिले')}</p>
      {!matches.length ? <div className="my-3 flex flex-wrap items-center gap-2"><strong>{tr('No buyers match these limits.','इन सीमाओं में कोई खरीदार नहीं मिला।')}</strong>
        {radius&&<button className="btn btn-line" onClick={()=>filter('radius','')}>{tr('Remove distance limit','दूरी की सीमा हटाएँ')}</button>}
        {age&&<button className="btn btn-line" onClick={()=>filter('age','')}>{tr('Include older reports','पुराने भाव भी देखें')}</button>}
        {budget&&<button className="btn btn-line" onClick={()=>filter('budget','')}>{tr('Remove budget limit','बजट सीमा हटाएँ')}</button>}</div>
      : layoutMap ? <MapFallback fallback={<Note>
          {tr('The map could not load on this device.', 'इस फ़ोन पर नक्शा नहीं खुल सका।')}{' '}
          <Link className="link" to={layoutLink(false)} state={{marketStart:start}}>{tr('Open mandi list','मंडी की सूची खोलें')}</Link>
        </Note>}>
          {renderMap(matches, name, key => {
            const row = matches.find(item => item.market === key)
            if (row) navigate(details(row), { state: returnState })
          })}
        </MapFallback>
      : <ul className="mt-2 divide-y divide-lane">{matches.map(r=><li className="py-3" key={r.key} id={'market-'+encodeURIComponent(r.market)}>
        <Link className="flex min-h-11 items-start justify-between gap-3 font-bold hover:underline" to={details(r)} state={returnState}><div><strong>{r.official?r.market:name(r.market)}</strong><small className="block font-normal text-muted">{r.district}
          {r.distance!=null&&' · '+num(r.distance)+' '+tr('km','किमी')+' '+(r.estimated?tr('estimated','अनुमानित'):tr('by road','सड़क से'))}</small></div>
          <div className="max-w-[46%] shrink-0 text-right"><strong>{sort==='distance'&&r.distance!=null ? num(r.distance)+' '+tr('km','किमी') :
            sort==='fare'&&r.transport!=null ? rupees(r.transport) : ['net','recommended'].includes(sort)&&r.net!=null ? rupees(r.net) : rupees(r.price)}</strong>
            <small className="block font-normal text-muted">{sort==='distance'?tr('from start','शुरुआती जगह से'):sort==='fare'?tr('transport for load','कुल भाड़ा'):['net','recommended'].includes(sort)?tr('take-home for load','पूरे माल पर हाथ में'):tr('per quintal','प्रति क्विंटल')}</small></div></Link>
        {r.advised&&<p className="my-1"><Plate>{tr('Recommended for this load','इस माल के लिए सुझाव')}{f?.action==='move'&&f.gain_total!=null?' · '+tr(`${rupees(f.gain_total)} more than ${name(f.compare_mandi||'')}`,`${name(f.compare_mandi||'')} से ${rupees(f.gain_total)} अधिक`):f?.action==='sell_here'?' · '+tr('Nearest comparable mandi','निकटतम तुलनीय मंडी'):''}</Plate></p>}
        <p>{r.official?tr('Government MSP','सरकारी MSP'):tr('Reported price','दर्ज भाव')} {rupees(r.price)}/{tr('qtl','क्विंटल')} · {r.date?day(r.date,lang,true):tr('Confirm buying at the centre','केंद्र पर ख़रीद की पुष्टि करें')}</p>
        {r.transport!=null&&<p>{tr('Transport','भाड़ा')} {rupees(r.transport)} · {tr('Take-home','हाथ में')} {rupees(r.net??0)}</p>}
        {r.buyer === 'mandi' && <ArrivalComparison arrivals={r.arrivals} qty={f?.qty_qtl} />}
        {r.unusual&&<p className="my-2 font-bold text-caution">{tr('Unusual price · confirm before travelling','असामान्य भाव · निकलने से पहले पुष्टि करें')}</p>}
      </li>)}</ul>}
      <p className="mt-4 flex flex-wrap gap-1.5"><Plate>{tr('Prices: Agmarknet via data.gov.in','भाव: एगमार्कनेट, data.gov.in से')}</Plate>
        {f?.assumed && <Plate assumed>{tr('Transport and mandi charges: assumed','भाड़ा और मंडी ख़र्च: अनुमानित')}</Plate>}</p>
    </>}
  </section>
}
