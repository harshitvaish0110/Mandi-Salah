// The farmer's answer: the verdict as the sign ahead, the mandis on an overhead gantry ranked by what the load keeps,
// the road there, the next 14 days as kilometre stones, the odds of waiting, and MSP on a facility-blue sign.
import { Suspense, lazy, useEffect, useState, type ReactNode } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import AllCrops from '../components/AllCrops'
import BuyerConfirmation from '../components/BuyerConfirmation'
import DetailSection from '../components/DetailSection'
import FollowUp from '../components/FollowUp'
import Gantry from '../components/Gantry'
import MspSign from '../components/MspSign'
import Odds from '../components/Odds'
import Outlook from '../components/Outlook'
import { Icon, Loading, Note, Page, Plate, Segmented, Sign, bearing, compass, directionsUrl, type IconName } from '../components/ui'
import { answerHref, ask, getAnswer, type Advice, type AlsoAnswer, type AnswerLang, type Facts, type Option, type Slots } from '../lib/api'
import { findCrop } from '../lib/crops'
import { cropName, day, mandiName, num, quintals, rupees, useUi, varietyName, vehicleName, type Strings, type UiLang } from '../lib/i18n'
import { weatherSummary } from '../lib/holdWeather'
import { remember, saveMine } from '../lib/mine'
import { useSpeaker } from '../lib/speech'
import { useSceneCrop } from '../lib/theme'

const SaleComparison = lazy(() => import('../components/SaleComparison'))
const DepartureSummary = lazy(() => import('../components/DepartureSummary'))
const RouteMap = lazy(() => import('../components/RouteMap'))   // MapLibre loads after the answer, not before it

// the price row's own source (CEDA's history fills days the live feed lacks)
const sourceName = (f: Facts) => f.source === 'ceda' ? 'CEDA Agri Market Data, Ashoka University' : 'Agmarknet via data.gov.in'
const atDistrictCentre = (o: Option) => /district-(centre|fallback)$/.test(o.geocode_source ?? '')
const DIALECTS: [AnswerLang, string, string][] = [['hi', 'हिंदी', 'hi'], ['awadhi', 'अवधी', 'hi'], ['bhojpuri', 'भोजपुरी', 'hi'], ['en', 'English', 'en']]

function headline(f: Facts, m: (s?: string) => string, lang: UiLang) {
  const em = (s: string) => <span className="text-milestone">{s}</span>
  const n = f.hold_days ?? 14
  const crop = cropName(f.crop, lang)
  if (f.hold_weather?.effect === 'conditional') {
    if (f.action === 'store') return lang === 'hi'
      ? <>कोल्ड स्टोर तक माल सूखा रख सकें तो ही {n} दिन रुकें</>
      : <>Wait {n} days only if you can keep the load dry until it reaches cold storage</>
    return lang === 'hi' ? <>माल सूखा रख सकें तो ही {n} दिन रुकें</> : <>Wait {n} days only if you can keep the load dry</>
  }
  if (lang === 'hi') {
    switch (f.action) {
      case 'move': case 'sell_here': return <>{em(m(f.best_mandi))} में इस हफ़्ते बेचें</>
      case 'hold': return <>{n} दिन रुकें, फिर {em(m(f.best_mandi))} में बेचें</>
      case 'store': return <>कोल्ड स्टोर में रखें, {n} दिन बाद {em(m(f.best_mandi))} में बेचें</>
      case 'sell_msp': return <>सरकारी क्रय केंद्र पर {em('MSP')} पर बेचें</>
      case 'no_price': return <>आस-पास {crop} का हाल का भाव नहीं आया</>
      case 'no_location': return <>अपना गाँव या ज़िला बताएँ</>
      default: return <>{crop} का MSP</>
    }
  }
  switch (f.action) {
    case 'move': case 'sell_here': return <>Sell at {em(m(f.best_mandi))} this week</>
    case 'hold': return <>Wait {n} days, then sell at {em(m(f.best_mandi))}</>
    case 'store': return <>Cold-store it, sell at {em(m(f.best_mandi))} in {n} days</>
    case 'sell_msp': return <>Sell at a government centre at {em('MSP')}</>
    case 'no_price': return <>No mandi near you reported {crop} this week</>
    case 'no_location': return <>Tell us your village or district</>
    default: return <>MSP for {crop}</>
  }
}

function why(f: Facts, m: (s?: string) => string, lang: UiLang): ReactNode {
  const q = f.qty_qtl ? quintals(f.qty_qtl) : ''
  const b = (s: string) => <b className="font-bold text-reflect">{s}</b>
  if (f.action === 'move' && f.gain_per_qtl) {
    return lang === 'hi'
      ? <>भाड़ा और ख़र्च काटकर {m(f.compare_mandi)} से {b(`${rupees(f.gain_per_qtl)} प्रति क्विंटल ज़्यादा`)}: आपके {q} क्विंटल पर लगभग {b(rupees(f.gain_total ?? 0))}।</>
      : <>You keep {b(`${rupees(f.gain_per_qtl)} more a quintal`)} than at {m(f.compare_mandi)} after transport and charges: about {b(rupees(f.gain_total ?? 0))} on your {q} quintals.</>
  }
  const c = f.msp_centre
  if (f.action === 'sell_msp' && c) {
    return lang === 'hi'
      ? <>भाड़ा काटकर केंद्र पर {b(`${rupees(c.net_per_qtl)} प्रति क्विंटल`)} बचेगा, {m(c.mandi)} मंडी में {rupees(c.mandi_net_per_qtl)}: {b(`${rupees(c.gain_per_qtl)} ज़्यादा`)}, आपके {q} क्विंटल पर लगभग {b(rupees(c.gain_total))}।</>
      : <>After transport you keep {b(`${rupees(c.net_per_qtl)} a quintal`)} at the centre against {rupees(c.mandi_net_per_qtl)} at {m(c.mandi)} mandi: {b(`${rupees(c.gain_per_qtl)} more`)}, about {b(rupees(c.gain_total))} on your {q} quintals.</>
  }
  if (f.action === 'sell_here') {
    return lang === 'hi'
      ? <>{m(f.best_mandi)} सबसे पास की मंडी है जहाँ हाल का भाव आया है। भाड़ा काटकर कोई दूसरी मंडी इतना ज़्यादा नहीं देती कि वहाँ जाना फ़ायदेमंद हो।</>
      : <>{m(f.best_mandi)} is the nearest mandi with a recent price. After transport, no other mandi pays enough more to be worth the trip.</>
  }
  if ((f.action === 'hold' || f.action === 'store') && f.hold_wins !== undefined) {
    return lang === 'hi'
      ? <>इस मौसम में पहले {b(`10 में से ${f.hold_wins} बार`)} रुकना फ़ायदेमंद रहा, {b(rupees(f.hold_cost ?? 0))} प्रति क्विंटल रोकने का ख़र्च काटकर भी।</>
      : <>At this time of year, waiting paid off {b(`${f.hold_wins} times in 10`)} before, even after holding costs of {b(rupees(f.hold_cost ?? 0))} a quintal.</>
  }
  return null
}

/** "How this answer was made": which part was AI, which was code. A rebuilt answer has no words to have read. */
function madeBy(a: Advice, t: Strings) {
  const parts = [t.madeHeard[a.channel ?? ''], a.query ? (a.slots.parser === 'llm'
    ? t.madeRead(a.model && a.model !== 'rules' ? a.model.split('/').pop() ?? a.model : 'LLM') : t.madeRules) : null,
  a.answer.rephrased_by_llm ? t.madeWorded : t.madeTemplate, t.madeNumbers]
  return parts.filter(Boolean) as string[]
}

const UNITS: Record<string, [string, string]> = { qtl: ['qtl', 'क्विंटल'], kg: ['kg', 'किलो'], tonne: ['tonne', 'टन'], bag: ['bags', 'बोरी'] }

/** Another crop named in the same question: its own answer's first sentence and link, or, when no load was said for
 *  it, a quantity box that asks the same question for that crop (never a guessed load). */
function AlsoCrop({ a, answerLang, busy, onAsk }: { a: AlsoAnswer; answerLang: 'en' | 'hi'; busy: boolean; onAsk: (qty: number) => void }) {
  const { lang, t } = useUi()
  const [qty, setQty] = useState('')
  const unit = a.unit ? UNITS[a.unit]?.[lang === 'hi' ? 1 : 0] ?? a.unit : ''
  const name = [a.variety ? varietyName(a.crop, a.variety, lang) : '', cropName(a.crop, lang)].filter(Boolean).join(' ')
  return (
    <li className="flex flex-col gap-2 py-3 first:pt-1 last:pb-1">
      <p className="font-bold">{name}{a.quantity != null ? ` · ${num(a.quantity)} ${unit}` : ''}</p>
      {a.id ? (
        <>
          {a.lead && <p lang={answerLang} className="text-[0.95rem] leading-snug">{a.lead}</p>}
          <Link to={answerHref({ id: a.id, q: a.q })} className="btn btn-line self-start">
            {t.openAlso}<Icon name="arrow" turn={90} className="size-4" />
          </Link>
        </>
      ) : (
        <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (Number(qty) > 0) onAsk(Number(qty)) }}>
          <label className="block"><span className="label">{t.alsoHowMuch}</span>
            <input type="number" inputMode="decimal" min="0.1" step="any" required value={qty} onChange={(e) => setQty(e.target.value)}
                   className="field !w-36" />
          </label>
          <button type="submit" disabled={busy} className="btn btn-primary">{t.alsoGet}</button>
        </form>
      )}
    </li>
  )
}

/** The same question with another load or vehicle: transport is paid per trip, so 45 quintals on a 40-quintal
 *  trolley is two trips, and the best mandi can change. Re-asks, so the engine does the sums. */
function LoadSwitch({ qty, vehicle, fleet, busy, onApply }: {
  qty: number; vehicle: string; fleet: Record<string, number>; busy: boolean; onApply: (qty: number, vehicle: string) => void
}) {
  const { lang, t } = useUi()
  const [q, setQ] = useState(String(qty))
  const [v, setV] = useState(vehicle)
  const n = Number(q)
  const ok = Number.isFinite(n) && n > 0 && n <= 10000 && (n !== qty || v !== vehicle)
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (ok) onApply(n, v) }} aria-busy={busy} aria-labelledby="load-h"
          className="panel p-3.5">
      <h2 id="load-h" className="font-extrabold">{t.loadTitle}</h2>
      <div className="mt-2 flex flex-wrap items-end gap-x-3 gap-y-2.5">
        <label className="w-28">
          <span className="label">{t.load} ({t.quintals})</span>
          <input type="number" inputMode="decimal" min={1} max={10000} step="any" required value={q} disabled={busy}
                 onChange={(e) => setQ(e.target.value)} className="field font-bold" />
        </label>
        <label className="min-w-0 basis-full sm:flex-1 sm:basis-48">     {/* a phone gives the menu its own row: Hindi vehicle names are long */}
          <span className="label">{t.vehicle}</span>
          <select value={v} disabled={busy} onChange={(e) => setV(e.target.value)} className="field font-semibold">
            <option value="">{t.cheapest}</option>
            {Object.entries(fleet).map(([k, cap]) => <option key={k} value={k}>{vehicleName(k, lang)} · {t.perTrip(num(cap))}</option>)}
          </select>
        </label>
        <button type="submit" disabled={busy || !ok} className="btn btn-white">{busy ? t.recomputing : t.recompute}</button>
      </div>
      <p className="cap mt-2">{t.loadHint}</p>
    </form>
  )
}

// the farmer's own transport cost: what they pay to take this load to the nearest mandi. The engine then costs every
// trip at that rate (its estimate scaled by the ratio sent here); the page computes no take-home itself
function TripCost({ near, x, name, busy, onApply }: {
  near: Option; x: number | null; name: string; busy: boolean; onApply: (x: number) => void
}) {
  const { t } = useUi()
  const ours = near.transport / (x ?? 1)                 // our estimate for this load and this trip
  const [rs, setRs] = useState('')
  const n = Number(rs)
  const ok = rs !== '' && n >= ours * 0.1 && n <= ours * 10
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (ok) onApply(Math.round((n / ours) * 10000) / 10000) }} aria-busy={busy}
          aria-labelledby="trip-h" className="panel p-3.5">
      <h2 id="trip-h" className="font-extrabold">{t.tripTitle}</h2>
      <p className="cap mt-1 max-w-[62ch]">
        {x ? t.tripYours(rupees(near.transport), name, rupees(ours)) : t.tripOurs(rupees(ours), name, num(near.road_km))}
        {' '}<Plate assumed>{t.assumed}</Plate>
      </p>
      <div className="mt-2 flex flex-wrap items-end gap-x-3 gap-y-2.5">
        <label className="w-60 max-w-full">
          <span className="label">{t.tripLabel} (₹)</span>
          <input type="number" inputMode="numeric" min={Math.ceil(ours * 0.1)} max={Math.floor(ours * 10)} step="any"
                 required value={rs} disabled={busy} onChange={(e) => setRs(e.target.value)} className="field font-bold" />
        </label>
        <button type="submit" disabled={busy || !ok} className="btn btn-line">{busy ? t.recomputing : t.tripApply}</button>
      </div>
    </form>
  )
}

function Glyph({ f, toward }: { f: Facts; toward: number | null }) {
  const name: IconName = f.action === 'hold' ? 'pause' : f.action === 'store' ? 'snow' : f.action === 'msp_only' ? 'rupee'
    : f.action === 'no_price' || f.action === 'no_location' ? 'info' : 'arrow'
  return <Icon name={name} turn={name === 'arrow' ? toward ?? 0 : 0} className="size-12 sm:size-16" />
}

export default function Answer() {
  const { id = '' } = useParams()
  const q = useSearchParams()[0].get('q') ?? undefined
  const passed = useLocation().state as Advice | null   // a re-ask hands its new answer over, so the rows rerank at once
  const { lang, t } = useUi()
  const [held, setData] = useState<Advice | null>(null)
  // the answer for this id: fetched, or handed over by a re-ask; while another loads, the last one stays up (busy)
  const data = held?.id === id ? held : passed?.id === id ? passed : held
  const stale = !!data && data.id !== id
  const [error, setError] = useState('')
  const [switching, setSwitching] = useState<AnswerLang | null>(null)
  const [reasking, setReasking] = useState(false)
  const [savedId, setSavedId] = useState('')
  const navigate = useNavigate()
  const speaker = useSpeaker(data?.answer.lang === 'en' ? 'en' : 'hi')
  useSceneCrop(data?.facts.crop)

  useEffect(() => {
    if (passed?.id === id) { remember(passed); return }
    let live = true
    getAnswer(id, undefined, q).then((d) => { if (live) { setData(d); setError(''); remember(d) } })
      .catch((e: Error) => live && setError(e.message))
    return () => { live = false }
  }, [id, q, passed])

  const switchDialect = (l: AnswerLang) => {
    if (!data || l === data.answer.lang) return
    setSwitching(l)
    getAnswer(id, l, q)
      .then((d) => setData({ ...data, answer: d.answer }))
      .catch((e: Error) => setError(e.message))
      .finally(() => setSwitching(null))
  }

  // the same question with one thing changed: a new answer, opened in place
  const reask = (change: Partial<Slots>) => {
    if (!data) return
    const o = data.facts.origin
    const pin = o && (['device', 'whatsapp'].includes(o.how) || !(data.slots.village || data.slots.district)) ? { lat: o.lat, lon: o.lon } : {}
    setError('')
    setReasking(true)
    ask({ slots: { ...data.slots, ...change }, lang: data.answer.lang, ...pin })
      .then((r) => (r.status === 'need_more' ? setError(t.notFound) : navigate(answerHref(r), { state: r, preventScrollReset: true })))
      .catch((e: Error) => setError(e.message))
      .finally(() => setReasking(false))
  }

  if (error && !data) {
    return (
      <Page>
        <Note kind="stop" role="alert"><p className="font-bold">{t.notFound}</p><p className="cap mt-1">{error}</p></Note>
        <Link to="/ask" className="btn btn-primary mt-5">{t.askAgain}</Link>
      </Page>
    )
  }
  if (!data) return <Page busy><Loading>{t.loading}</Loading></Page>

  const f = data.facts
  const m = (s?: string) => (s ? mandiName(s, lang, data.names_hi) : '')
  const s = data.slots
  const crop = cropName(f.crop, lang)
  const variety = f.variety ? varietyName(f.crop, f.variety, lang) : ''
  const varieties = findCrop(f.crop)?.varieties ?? []
  const asked = [
    variety ? `${variety} ${crop}` : crop,
    f.qty_qtl ? `${quintals(f.qty_qtl)} ${lang === 'hi' ? 'क्विंटल' : 'qtl'}` : null,
    s.vehicle ? vehicleName(s.vehicle, lang) : f.options?.length ? `${vehicleName(f.options[0].vehicle, lang)} (${t.assumed})` : null,
    s.village || s.district || f.origin?.label,
  ].filter(Boolean)

  // the road to the advised mandi, or to the purchase centre when the advice is to sell there at MSP
  const best = f.options?.find((o) => o.market === f.best_mandi)
  const place = s.village || s.district || f.origin?.label || ''
  const spot = f.action === 'sell_msp' ? f.msp_centre?.centre : null
  const dest = !f.origin ? null : spot
    ? { name: spot.name, lat: spot.lat, lon: spot.lon, km: f.msp_centre!.km, est: true, approx: false, url: directionsUrl(f.origin, spot) }
    : best && f.action !== 'sell_msp'
      ? { name: m(best.market), lat: best.lat, lon: best.lon, km: best.road_km, est: best.distance_how === 'estimate',
          approx: atDistrictCentre(best),
          url: directionsUrl(f.origin, atDistrictCentre(best) ? `${best.market.replace(/\s*APMC$/, '')}, ${best.district}, Uttar Pradesh` : best) }
      : null
  const toward = f.origin && dest ? bearing(f.origin, dest) : null

  const answerLang = data.answer.lang === 'en' ? 'en' : 'hi'
  // the sign's line echoes only the action clause; the figures are stated once, in the line below it
  const lead = (data.answer.part_texts?.[0] ?? data.answer.text).split(/(?<=[।.])\s/)[0]
  const reason = why(f, m, lang)
  const nearest = f.options?.find((o) => o.market === f.compare_mandi)

  const verdict = (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-muted">
        {t.youAsked}: <b className="font-bold text-reflect">{asked.join(' · ')}</b> · {t.realData}
        {data.query && <span lang="hi" className="mt-0.5 hidden truncate italic sm:block">“{data.query}”</span>}
      </p>
      <Sign arrive={data.id} aria-labelledby="ans-h" className="!px-5 !py-5 sm:!px-7 sm:!py-6">
        <div className="flex items-start gap-4 sm:gap-5">
          <span className="mt-1 text-reflect"><Glyph f={f} toward={toward} /></span>
          <div className="min-w-0">
            <h1 id="ans-h" className="text-[1.875rem] font-extrabold leading-[1.1] tracking-[-0.015em] sm:text-[2.5rem]">
              {headline(f, m, lang)}
            </h1>
            {toward !== null && dest && (
              <p className="mt-1.5 text-[0.9375rem] font-semibold text-sign-ink">
                {t.byRoad(num(dest.km), dest.est)} · {t.toward(compass(toward, lang))}
              </p>
            )}
          </div>
        </div>
        <p lang={answerLang} className="mt-4 text-[1.125rem] font-semibold leading-snug sm:text-[1.25rem]">{lead}</p>
        <div className="mt-3.5 flex flex-wrap items-center gap-2.5">
          <Segmented label={t.inYourLanguage} value={data.answer.lang} options={DIALECTS} onChange={switchDialect} busy={switching} />
          {dest && (
            <a href={dest.url} target="_blank" rel="noreferrer" className="btn btn-primary">
              <Icon name="pin" className="size-5" />{t.directions}<span className="sr-only"> ({dest.name})</span>
            </a>
          )}
          {speaker.available && data.answer.voice_text && (
            <button type="button" onClick={() => speaker.toggle(data.answer.voice_text ?? '')} aria-pressed={speaker.speaking}
                    className="btn btn-white">
              <Icon name={speaker.speaking ? 'stop' : 'speaker'} className="size-5" />
              {speaker.speaking ? t.stop : t.listen}
            </button>
          )}
        </div>
        {reason && <p className="mt-4 max-w-[60ch] text-[1rem] leading-relaxed text-sign-ink">{reason}</p>}
        {f.price_date && (
          <p className="mt-3 flex flex-wrap gap-1.5">
            <Plate>{t.source}: {sourceName(f)}, {day(f.price_date, lang, true)}</Plate>
            {f.assumed && <Plate assumed>{t.costs}: {t.assumed}</Plate>}
          </p>
        )}
      </Sign>
      {f.hold_weather && (
        <section className="panel px-4 py-3.5" aria-labelledby="hold-weather-h">
          <h2 id="hold-weather-h" className="h-sec">{lang === 'hi' ? 'भंडारण और मौसम' : 'Weather and storage'}</h2>
          <p className="mt-1">{weatherSummary(f.hold_weather, lang)}</p>
          <p className="cap mt-1">{place && <>{place} · </>}
            <a href="https://open-meteo.com/" target="_blank" rel="noreferrer" className="link">{f.hold_weather.source}</a>
            {f.hold_weather.status === 'rain' && <> · {day(f.hold_weather.from_date, lang)} – {day(f.hold_weather.to_date, lang, true)}</>}
          </p>
          {f.hold_weather.status === 'rain' && (
            <fieldset className="mt-3" disabled={stale || reasking || !!switching} aria-busy={reasking}>
              <legend className="font-bold">{lang === 'hi' ? 'बारिश के समय माल कहाँ रहेगा?' : 'Where will this load be during the rain?'}</legend>
              <div className="mt-1 flex flex-wrap gap-2">
                {(['covered', 'exposed'] as const).map(exposure => (
                  <button key={exposure} type="button" aria-pressed={s.storage_exposure === exposure}
                          className={s.storage_exposure === exposure ? 'btn btn-primary' : 'btn btn-line'}
                          onClick={() => { if (s.storage_exposure !== exposure) reask({ storage_exposure: exposure }) }}>
                    {exposure === 'covered' ? (lang === 'hi' ? 'सूखी जगह में' : 'Dry, under cover') : (lang === 'hi' ? 'खुले में' : 'Exposed to rain')}
                  </button>
                ))}
              </div>
              {reasking && <p role="status" className="cap mt-2">{t.recomputing}</p>}
            </fieldset>
          )}
        </section>
      )}
      {data.rebuilt && <Note>{t.rebuilt}</Note>}
      {data.answer.dialect_fallback && data.answer.lang === 'hi' && <Note>{t.dialectFallback}</Note>}
      {f.variety_found === false && variety && f.compared_variety && (
        <Note kind="caution">{t.varietyMissing(variety, lang === 'hi' ? crop : crop.toLowerCase(), f.compared_variety[lang])}</Note>
      )}
      {f.price_check && <Note kind="caution">{t.checkPriceNote}</Note>}
      {data.combined && <AllCrops c={data.combined} name={m} />}
      {data.also?.length ? (
        <section aria-labelledby="also-h" className="panel px-4 py-3.5">
          <h2 id="also-h" className="font-bold">{t.alsoAsked}</h2>
          <ul className="mt-2 divide-y divide-lane">
            {data.also.map((a) => (
              <AlsoCrop key={a.crop} a={a} answerLang={answerLang} busy={reasking}
                        onAsk={(qty) => reask({ crop: a.crop, variety: a.variety, quantity: qty, unit: 'qtl', storage_exposure: null, also: [] })} />
            ))}
          </ul>
        </section>
      ) : null}
      {error && <Note kind="stop" role="alert">{error}</Note>}
      {!data.answer.wording_reviewed && data.answer.lang !== 'hi' && data.answer.lang !== 'en' && <p className="cap">{t.reviewPending}</p>}
    </div>
  )

  const route = f.origin && dest && (
    <DetailSection id="route-h" title={t.routeTo(dest.name)} defer>
      <p className="pb-2 text-sm font-semibold text-muted">{t.byRoad(num(dest.km), dest.est)}</p>
      <Suspense fallback={<div className="h-64 w-full rounded-[10px] border-[1.5px] border-lane bg-asphalt-2 lg:h-72" />}>
        <RouteMap from={f.origin} to={dest} region={t.routeRegion(place, dest.name)} straightNote={t.straightNote}
                  loading={t.mapLoading} failed={t.mapFailed} />
      </Suspense>
      <ul className="flex flex-wrap gap-x-5 gap-y-1 pt-2 text-[0.8125rem] text-muted">
        <li className="flex items-center gap-1.5"><i aria-hidden="true" className="inline-block size-3 border-[2.5px] border-ink bg-paper outline outline-1 outline-edge" />{place}</li>
        <li className="flex items-center gap-1.5"><i aria-hidden="true" className="inline-block size-3 bg-milestone" />{dest.name}</li>
      </ul>
      {dest.approx && <p className="cap pt-1">{t.approxNote}</p>}
      <a href={dest.url} target="_blank" rel="noreferrer" className="btn btn-line mt-3 w-full">
        <Icon name="pin" className="size-5" />{t.directions}<Icon name="out" className="size-4 text-muted" />
      </a>
    </DetailSection>
  )

  const gantry = f.options?.length ? (
    <DetailSection id="compare-h" title={t.compareCosts}>
      <div className="flex flex-col gap-3">
        {f.compared && (
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
            <p className="text-sm">{t.comparedOn}: <b className="font-bold">{f.compared[lang]}</b></p>
            {varieties.length > 0 && (
              <label className="flex min-w-0 items-center gap-2 text-sm">
                <span className="shrink-0 font-semibold text-muted">{t.yourVariety}</span>
                <select value={f.variety ?? ''} disabled={reasking} aria-busy={reasking} onChange={(e) => reask({ variety: e.target.value || null })}
                        className="field min-w-0 !w-auto max-w-[14rem] font-semibold">
                  <option value="">{t.anyVariety}</option>
                  {varieties.map((v) => <option key={v.key} value={v.key}>{v[lang]}{v.in_feed ? '' : t.notInFeed}</option>)}
                </select>
              </label>
            )}
          </div>
        )}
        {f.fleet && f.qty_qtl ? <LoadSwitch key={data.id} qty={f.qty_qtl} vehicle={s.vehicle ?? ''} fleet={f.fleet}
                                            busy={reasking} onApply={(qty, vehicle) => reask({ quantity: qty, unit: 'qtl', vehicle: vehicle || null })} /> : null}
        <Gantry options={f.options} pick={f.action === 'sell_msp' ? '' : f.best_mandi ?? ''} origin={f.origin} namesHi={data.names_hi} today={f.today} qty={f.qty_qtl} planLink={!stale}
                footer={<p className="flex flex-wrap gap-1.5 pb-1"><Plate>{t.source}: {sourceName(f)}</Plate><Plate assumed>{t.costs}: {t.assumed}</Plate></p>} />
        {nearest && nearest.transport > 0 && (
          <TripCost key={`trip-${data.id}`} near={nearest} x={f.transport_x ?? null} name={m(nearest.market)} busy={reasking}
                    onApply={(x) => reask({ transport_x: x })} />
        )}
      </div>
    </DetailSection>
  ) : null

  return (
    <Page wide className="max-w-[60rem]!" busy={stale || reasking}>
      {verdict}
      <div className="mt-4 flex flex-wrap items-center gap-3">
        {f.qty_qtl && f.action !== 'msp_only' ? (savedId === data.id
          ? <Link to="/my" className="btn btn-line">{t.savedMine}</Link>
          : <button type="button" onClick={() => { saveMine(data); setSavedId(data.id) }} className="btn btn-line">{t.saveMine}</button>) : null}
        <Link to="/ask" className="btn btn-line">{t.askAgain}</Link>
      </div>

      <div className="panel mt-6 divide-y divide-lane">
        {f.action === 'sell_msp' && <MspSign f={f} lang={lang} namesHi={data.names_hi} />}
        {gantry}
        {route}
        {Boolean(f.qty_qtl && (f.options?.length || f.msp_centre)) && (
          <DetailSection id="tools-h" defer title={lang === 'hi' ? 'बिक्री के विकल्प और यात्रा सार' : 'Compare sale options and plan your trip'}>
            <Link className="link inline-flex min-h-11 items-center" to={'/dashboard?view=markets&crop=' + f.crop}
                  state={{ marketAdvice: data }}>
              {lang === 'hi' ? 'इस माल के लिए पास की मंडियाँ खोजें' : 'Find nearby mandis for this load'}
            </Link>
            <Suspense fallback={<Loading>{t.loading}</Loading>}>
              <SaleComparison key={data.id} advice={data} />
              {f.action === 'sell_msp' && <DepartureSummary advice={data} dest={dest} />}
            </Suspense>
          </DetailSection>
        )}
        {!stale && f.qty_qtl != null && f.qty_qtl > 0 && f.action !== 'msp_only' && (
          <DetailSection id="buyers-h" title={lang === 'hi' ? 'खरीदार से सौदा तय? बाकी माल का हिसाब' : 'Agreed with a buyer? Plan the rest'}>
            <BuyerConfirmation key={data.id} planId={data.id} crop={f.crop} load={f.qty_qtl} options={f.options} namesHi={data.names_hi} />
          </DetailSection>
        )}
        {(f.calendar || !!f.options?.length || (f.hold_wins !== undefined && !!f.hold_days)) && (
          <DetailSection id="forecast-h" title={t.priceOutlook}>
            <div className="flex flex-col gap-4">
              {f.calendar ? <Outlook cal={f.calendar} mandi={m(f.calendar.market)} /> : f.options?.length ? <p className="cap">{t.noOutlook}</p> : null}
              <Odds f={f} />
            </div>
          </DetailSection>
        )}
        {f.action !== 'sell_msp' && <MspSign f={f} lang={lang} namesHi={data.names_hi} />}
        <FollowUp key={data.id} data={data} />
        {!!data.answer.part_texts?.length && (
          <DetailSection id="full-h" title={t.fullAnswer}>
            <p lang={answerLang} className="text-[1.0625rem] leading-relaxed">{data.answer.text}</p>
          </DetailSection>
        )}
        <DetailSection id="made-h" title={t.madeTitle}>
          <ul className="flex flex-col gap-1 text-sm">
            {madeBy(data, t).map((x) => <li key={x} className="flex items-start gap-1.5"><Icon name="check" className="mt-[3px] size-3.5" />{x}</li>)}
          </ul>
          <h3 className="mt-4 font-bold">{t.sources}</h3>
          <p className="mt-1 flex flex-wrap gap-1.5">
            {f.msp.has_msp
              ? <Plate>{t.msp} {rupees(f.msp.msp_rs_per_qtl ?? 0)} {t.perQtl}{f.msp.source_url && <> · <a href={f.msp.source_url} target="_blank" rel="noreferrer">{lang === 'hi' ? 'स्रोत' : 'source'}</a></>}</Plate>
              : f.msp.known ? <Plate>{t.noMsp(crop)}</Plate> : null}
            {f.price_date && <Plate>{t.source}: {sourceName(f)}, {day(f.price_date, lang, true)}</Plate>}
            {f.assumed && <Plate assumed>{t.costs}: {t.assumed}</Plate>}
            {f.calendar && <Plate>{t.history}: CEDA Agri Market Data, Ashoka University</Plate>}
          </p>
        </DetailSection>
      </div>
    </Page>
  )
}
