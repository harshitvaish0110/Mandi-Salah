import { Suspense, lazy, useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import Calendar from '../components/Calendar'
import FollowUp from '../components/FollowUp'
import MspPanel from '../components/MspPanel'
import Odds from '../components/Odds'
import TakeHome from '../components/TakeHome'
import { answerHref, ask, getAnswer, type Advice, type AnswerLang, type Facts, type Option } from '../lib/api'
import { findCrop } from '../lib/crops'
import { cropName, day, mandiName, num, rupees, useUi, varietyName, vehicleName, type Strings, type UiLang } from '../lib/i18n'
import { useSpeaker } from '../lib/speech'

const RouteMap = lazy(() => import('../components/RouteMap'))   // MapLibre loads after the answer, not before it

/** Google Maps directions from where we located the farmer (their pin, or the place they typed or said) to the mandi.
 *  A mandi we could only place at its district centre is looked up by name instead. */
// the price row's own source (CEDA's history fills days the live feed lacks)
const sourceName = (f: Facts) => f.source === 'ceda' ? 'CEDA Agri Market Data, Ashoka University' : 'Agmarknet via data.gov.in'
const atDistrictCentre = (o: Option) => /district-(centre|fallback)$/.test(o.geocode_source ?? '')

function directions(from: { lat: number; lon: number }, o: Option) {
  return 'https://www.google.com/maps/dir/?' + new URLSearchParams({
    api: '1', travelmode: 'driving', origin: `${from.lat},${from.lon}`,
    destination: atDistrictCentre(o) ? `${o.market.replace(/\s*APMC$/, '')}, ${o.district}, Uttar Pradesh` : `${o.lat},${o.lon}`,
  })
}

const DIALECTS: [AnswerLang, string][] = [['hi', 'हिंदी'], ['awadhi', 'अवधी'], ['bhojpuri', 'भोजपुरी'], ['en', 'English']]

function headline(f: Facts, m: (s?: string) => string, lang: UiLang) {
  const em = (s: string) => <em className="not-italic text-panchang">{s}</em>
  const n = f.hold_days ?? 14
  const crop = cropName(f.crop, lang)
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

function why(f: Facts, m: (s?: string) => string, lang: UiLang) {
  const q = f.qty_qtl ? num(f.qty_qtl) : ''
  const b = (s: string) => <b className="font-semibold text-ink">{s}</b>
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

/** The same question with another load or vehicle: transport is paid per trip, so 45 quintals on a 40-quintal
 *  trolley is two trips, and the best mandi can change. Re-asks like the variety menu, so the engine does the sums. */
/** "How this answer was made": which part was AI, which was code. A rebuilt answer has no words to have read. */
function madeBy(a: Advice, t: Strings) {
  const parts = [t.madeHeard[a.channel ?? ''], a.query ? (a.slots.parser === 'llm'
    ? t.madeRead(a.model && a.model !== 'rules' ? a.model.split('/').pop() ?? a.model : 'LLM') : t.madeRules) : null,
  a.answer.rephrased_by_llm ? t.madeWorded : t.madeTemplate, t.madeNumbers]
  return parts.filter(Boolean)
}

function LoadSwitch({ qty, vehicle, fleet, busy, onApply }: {
  qty: number; vehicle: string; fleet: Record<string, number>; busy: boolean; onApply: (qty: number, vehicle: string) => void
}) {
  const { lang, t } = useUi()
  const [q, setQ] = useState(String(qty))
  const [v, setV] = useState(vehicle)
  const n = Number(q)
  const ok = Number.isFinite(n) && n > 0 && n <= 10000 && (n !== qty || v !== vehicle)
  const field = 'min-h-10 border-[1.5px] border-ink bg-paper px-2 font-semibold disabled:cursor-wait'
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (ok) onApply(n, v) }} aria-busy={busy}
          className="mb-3 flex flex-wrap items-end gap-x-3 gap-y-2 border-y border-rule py-2 text-sm">
      <p className="w-full font-semibold">{t.loadTitle}</p>
      <label className="flex flex-col gap-0.5">
        <span className="text-xs text-muted">{t.load}</span>
        <span className="flex items-center gap-1.5">
          <input type="number" inputMode="decimal" min={1} max={10000} step="any" required value={q} disabled={busy}
                 onChange={(e) => setQ(e.target.value)} className={`${field} w-20`} />
          {t.quintals}
        </span>
      </label>
      <label className="flex min-w-0 flex-col gap-0.5">
        <span className="text-xs text-muted">{t.vehicle}</span>
        <select value={v} disabled={busy} onChange={(e) => setV(e.target.value)} className={`${field} min-w-0`}>
          <option value="">{t.cheapest}</option>
          {Object.entries(fleet).map(([k, cap]) => <option key={k} value={k}>{vehicleName(k, lang)} · {t.perTrip(num(cap))}</option>)}
        </select>
      </label>
      <button type="submit" disabled={busy || !ok}
              className="min-h-10 bg-ink px-3 font-semibold text-white hover:bg-ink/90 disabled:cursor-not-allowed disabled:opacity-50">
        {busy ? t.recomputing : t.recompute}
      </button>
      <p className="w-full text-xs text-muted">{t.loadHint}</p>
    </form>
  )
}

export default function Answer() {
  const { id = '' } = useParams()
  const q = useSearchParams()[0].get('q') ?? undefined
  const { lang, t } = useUi()
  const [data, setData] = useState<Advice | null>(null)
  const [error, setError] = useState('')
  const [switching, setSwitching] = useState<AnswerLang | null>(null)
  const [reasking, setReasking] = useState(false)
  const navigate = useNavigate()
  const speaker = useSpeaker(data?.answer.lang === 'en' ? 'en' : 'hi')

  useEffect(() => {
    let live = true
    getAnswer(id, undefined, q).then((d) => live && setData(d)).catch((e: Error) => live && setError(e.message))
    return () => { live = false }
  }, [id, q])

  const switchDialect = (l: AnswerLang) => {
    if (!data || l === data.answer.lang) return
    setSwitching(l)
    getAnswer(id, l, q)
      .then((d) => setData((cur) => (cur ? { ...cur, answer: d.answer } : d)))
      .catch((e: Error) => setError(e.message))
      .finally(() => setSwitching(null))
  }

  // the same question for another variety: a new answer, compared on that variety where nearby mandis report it
  const pickVariety = (v: string) => {
    if (!data) return
    const o = data.facts.origin
    const pin = o && !(data.slots.village || data.slots.district) ? { lat: o.lat, lon: o.lon } : {}
    setReasking(true)
    ask({ slots: { ...data.slots, variety: v || null }, lang: data.answer.lang, ...pin })
      .then((r) => (r.status === 'need_more' ? setError(t.notFound) : navigate(answerHref(r))))
      .catch((e: Error) => setError(e.message))
      .finally(() => setReasking(false))
  }

  // the same question with another load or vehicle (LoadSwitch)
  const pickLoad = (qty: number, vehicle: string) => {
    if (!data) return
    const o = data.facts.origin
    const pin = o && !(data.slots.village || data.slots.district) ? { lat: o.lat, lon: o.lon } : {}
    setReasking(true)
    ask({ slots: { ...data.slots, quantity: qty, unit: 'qtl', vehicle: vehicle || null }, lang: data.answer.lang, ...pin })
      .then((r) => (r.status === 'need_more' ? setError(t.notFound) : navigate(answerHref(r))))
      .catch((e: Error) => setError(e.message))
      .finally(() => setReasking(false))
  }

  if (error && !data) {
    return <main className="mx-auto max-w-2xl px-4 py-10"><p className="text-lg">{t.notFound}</p>
      <p className="mt-1 text-sm text-muted">{error}</p><Link to="/" className="mt-4 inline-block font-semibold">{t.askAgain}</Link></main>
  }
  if (!data) return <main className="mx-auto max-w-2xl px-4 py-10 text-muted" aria-busy="true">{t.loading}</main>

  const f = data.facts
  const m = (s?: string) => (s ? mandiName(s, lang, data.names_hi) : '')
  const s = data.slots
  const crop = cropName(f.crop, lang)
  const variety = f.variety ? varietyName(f.crop, f.variety, lang) : ''
  const varieties = findCrop(f.crop)?.varieties ?? []
  const asked = [
    variety ? `${variety} ${crop}` : crop,
    f.qty_qtl ? `${num(f.qty_qtl)} ${lang === 'hi' ? 'क्विंटल' : 'qtl'}` : null,
    s.vehicle ? vehicleName(s.vehicle, lang) : f.options?.length ? `${vehicleName(f.options[0].vehicle, lang)} (${t.assumed})` : null,
    s.village || s.district || f.origin?.label,
  ].filter(Boolean)

  // the road to the advised mandi, or to the purchase centre when the advice is to sell there at MSP
  const best = f.origin && f.options?.find((o) => o.market === f.best_mandi)
  const place = s.village || s.district || f.origin?.label || ''
  const spot = f.action === 'sell_msp' ? f.msp_centre?.centre : null
  const dest = !f.origin ? null : spot
    ? { name: spot.name, lat: spot.lat, lon: spot.lon, km: f.msp_centre!.km, est: true, approx: false,
        url: 'https://www.google.com/maps/dir/?' + new URLSearchParams({ api: '1', travelmode: 'driving',
          origin: `${f.origin.lat},${f.origin.lon}`, destination: `${spot.lat},${spot.lon}` }) }
    : best && f.action !== 'sell_msp'
      ? { name: m(best.market), lat: best.lat, lon: best.lon, km: best.road_km, est: best.distance_how === 'estimate',
          approx: atDistrictCentre(best), url: directions(f.origin, best) }
      : null
  const route = f.origin && dest && (
    <section aria-labelledby="route-h" className="order-first border-t-2 border-ink pt-2 lg:order-none">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 pb-2">
        <h2 id="route-h" className="text-[0.95rem] font-bold">{t.routeTo(dest.name)}</h2>
        <p className="text-sm text-muted">{t.byRoad(num(dest.km), dest.est)}</p>
      </div>
      <Suspense fallback={<div className="h-64 w-full border border-rule bg-paper-dim lg:h-72" />}>
        <RouteMap from={f.origin} to={dest} region={t.routeRegion(place, dest.name)} straightNote={t.straightNote}
                  loading={t.mapLoading} failed={t.mapFailed} />
      </Suspense>
      <ul className="flex flex-wrap gap-x-5 gap-y-1 pt-2 text-xs text-muted">
        <li className="flex items-center gap-1.5"><i aria-hidden="true" className="inline-block size-3 border-[2.5px] border-ink bg-paper" />{place}</li>
        <li className="flex items-center gap-1.5"><i aria-hidden="true" className="inline-block size-3 border-[1.5px] border-ink bg-panchang" />{dest.name}</li>
      </ul>
      {dest.approx && <p className="pt-1 text-xs text-muted">{t.approxNote}</p>}
      <a href={dest.url} target="_blank" rel="noreferrer"
         className="mt-3 flex min-h-11 items-center justify-center gap-2 bg-ink px-4 font-semibold text-white hover:bg-ink/90">
        <svg aria-hidden="true" viewBox="0 0 16 16" className="size-4 shrink-0">
          <path d="M8 1.5 14.5 8 8 14.5 1.5 8z" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
          <path d="M6 10V7.5h3.5M8 5.5l2 2-2 2" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="square" />
        </svg>
        {t.directions}
      </a>
    </section>
  )

  const answerLang = data.answer.lang === 'en' ? 'en' : 'hi'
  // the dialect line echoes only the action clause; the figures are stated once, in the line below it
  const lead = (data.answer.part_texts?.[0] ?? data.answer.text).split(/(?<=[।.])\s/)[0]

  const table = f.options?.length ? (
    <div>
      {f.fleet && f.qty_qtl ? <LoadSwitch key={data.id} qty={f.qty_qtl} vehicle={s.vehicle ?? ''} fleet={f.fleet}
                                          busy={reasking} onApply={pickLoad} /> : null}
      <TakeHome options={f.options} pick={f.best_mandi ?? ''} namesHi={data.names_hi} today={f.today} />
    </div>
  ) : null

  const sources = (
    <>
      {f.msp.has_msp ? (
        <p><b className="font-semibold text-ink">{t.msp} {rupees(f.msp.msp_rs_per_qtl ?? 0)}</b> {t.perQtl}
          {f.msp.source_url && <> · <a href={f.msp.source_url} target="_blank" rel="noreferrer">{lang === 'hi' ? 'स्रोत' : 'source'}</a></>}
        </p>
      ) : f.msp.known ? <p>{t.noMsp(cropName(f.crop, lang))}</p> : null}
      {f.price_date && <p>{t.source}: <b className="font-semibold text-ink">{sourceName(f)}, {day(f.price_date, lang, true)}</b></p>}
      {f.assumed && <p>{t.costs}: <span className="font-semibold text-assumed">{t.assumed}</span></p>}
      {f.calendar && <p>{t.history}: CEDA Agri Market Data, Ashoka University</p>}
      <Link to="/" className="mt-3 inline-block text-sm font-semibold text-ink">{t.askAgain}</Link>
    </>
  )

  return (
    <main className="mx-auto max-w-5xl px-4 pb-10">
      <p className="border-b border-rule py-2 text-sm text-muted">
        {t.youAsked}: <b className="font-semibold text-ink">{asked.join(' · ')}</b> · {t.realData}
        {data.query && <span className="mt-0.5 hidden truncate italic sm:block">“{data.query}”</span>}
      </p>
      {data.rebuilt && <p role="note" className="mt-2 border-l-4 border-assumed bg-paper-dim px-3 py-2 text-sm">{t.rebuilt}</p>}

      <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:gap-10">
        <div>
          <section aria-labelledby="ans-h" className="pt-4 pb-4">
            <h1 className="font-display text-[2.125rem] leading-[1.05] text-balance lg:text-[2.75rem]">{headline(f, m, lang)}</h1>
            <h2 id="ans-h" className="sr-only">{t.inYourLanguage}</h2>
            <div className="mt-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
              <p lang={answerLang} className="text-[1.15rem] leading-snug font-semibold">{lead}</p>
              <div className="flex flex-wrap gap-2">
              <div role="group" aria-label={t.inYourLanguage} className="flex border-[1.5px] border-ink">
                {DIALECTS.map(([l, label]) => (
                  <button key={l} type="button" aria-pressed={data.answer.lang === l} disabled={switching !== null}
                          onClick={() => switchDialect(l)}
                          className={`min-h-10 px-2.5 text-sm font-semibold transition-colors disabled:cursor-wait ${
                            data.answer.lang === l ? 'bg-ink text-white' : 'hover:bg-paper-dim'}`}>
                    {switching === l ? '…' : label}
                  </button>
                ))}
              </div>
              {speaker.available && data.answer.voice_text && (
                <button type="button" onClick={() => speaker.toggle(data.answer.voice_text ?? '')} aria-pressed={speaker.speaking}
                        className={`flex min-h-10 items-center gap-1.5 border-[1.5px] border-ink px-3 text-sm font-semibold ${
                          speaker.speaking ? 'bg-ink text-white' : 'hover:bg-paper-dim'}`}>
                  <svg aria-hidden="true" viewBox="0 0 16 16" className="size-4 shrink-0">
                    <path d="M2 6h3l4-3.5v11L5 10H2z" fill="currentColor" />
                    <path d="M11.5 5.5a3.5 3.5 0 0 1 0 5M13.5 3.5a6.5 6.5 0 0 1 0 9" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="square" />
                  </svg>
                  {speaker.speaking ? t.stop : t.listen}
                </button>
              )}
              </div>
            </div>
            {data.answer.dialect_fallback && data.answer.lang === 'hi' && <p role="note" className="mt-2 text-sm text-muted">{t.dialectFallback}</p>}
            {why(f, m, lang) && <p className="mt-2 max-w-[60ch] text-[0.95rem] leading-snug text-muted">{why(f, m, lang)}</p>}
            {f.price_date && (
              <p className="mt-1 text-xs text-muted">
                {sourceName(f)}, {day(f.price_date, lang, true)}
                {f.assumed && <> · {lang === 'hi' ? 'ख़र्च' : 'costs'} <span className="font-semibold text-assumed">{t.assumed}</span></>}
              </p>
            )}
            {f.compared && f.options?.length ? (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-y border-rule py-2">
                <p className="text-sm">{t.comparedOn}: <b className="font-semibold">{f.compared[lang]}</b></p>
                {varieties.length > 0 && (
                  <label className="flex max-w-full items-center gap-2 text-sm">
                    <span className="whitespace-nowrap">{t.yourVariety}</span>
                    <select value={f.variety ?? ''} disabled={reasking} aria-busy={reasking}
                            onChange={(e) => pickVariety(e.target.value)}
                            className="min-h-10 min-w-0 border-[1.5px] border-ink bg-paper px-2 font-semibold disabled:cursor-wait">
                      <option value="">{t.anyVariety}</option>
                      {varieties.map((v) => <option key={v.key} value={v.key}>{v[lang]}{v.in_feed ? '' : t.notInFeed}</option>)}
                    </select>
                  </label>
                )}
              </div>
            ) : null}
            {f.variety_found === false && variety && f.compared_variety && (
              <p role="note" className="mt-2 border-2 border-marigold bg-marigold-wash px-3 py-2 text-sm font-medium">
                {t.varietyMissing(variety, lang === 'hi' ? crop : crop.toLowerCase(), f.compared_variety[lang])}
              </p>
            )}
            {error && <p className="mt-1 text-xs text-muted">{error}</p>}
            {f.price_check && (
              <p role="note" className="mt-3 border-2 border-marigold bg-marigold-wash px-3 py-2 text-sm font-medium">{t.checkPriceNote}</p>
            )}
            {data.answer.part_texts?.length ? (
              <details className="group mt-1">
                <summary className="flex min-h-10 cursor-pointer list-none items-center gap-2 py-2 text-sm font-semibold [&::-webkit-details-marker]:hidden">
                  <svg aria-hidden="true" viewBox="0 0 12 12" className="size-3 shrink-0 transition-transform group-open:rotate-90">
                    <path d="M4 2l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="square" />
                  </svg>
                  {t.fullAnswer}
                </summary>
                <p lang={answerLang} className="pb-1 text-[1.05rem] leading-relaxed">{data.answer.text}</p>
              </details>
            ) : null}
            {!data.answer.wording_reviewed && data.answer.lang !== 'hi' && data.answer.lang !== 'en' && (
              <p className="text-xs text-muted">{t.reviewPending}</p>
            )}
            <p className="mt-2 text-xs leading-relaxed text-muted">
              <b className="font-semibold text-ink">{t.madeTitle}:</b> {madeBy(data, t).join(' · ')}
            </p>
            <FollowUp key={data.id} data={data} />
          </section>
          {/* desktop: the take-home table, the direct proof of the gain sentence, sits under it; the phone keeps it
              after the calendar (rendered there instead, below) */}
          {table && <div className="hidden lg:block">{table}</div>}
        </div>

        <div className="flex flex-col gap-4 lg:pt-4">
          {/* a centre sale is the advice itself: the panel leads the column (and follows the advice on a phone) */}
          {f.action === 'sell_msp' && <MspPanel f={f} lang={lang} namesHi={data.names_hi} />}
          {f.calendar
            ? <Calendar cal={f.calendar} today={f.today} mandi={m(f.calendar.market)} />
            : f.options?.length ? <p className="border-t-2 border-ink pt-2 text-sm text-muted">{t.noOutlook}</p> : null}
          <Odds f={f} lang={lang} />
          {f.action !== 'sell_msp' && <MspPanel f={f} lang={lang} namesHi={data.names_hi} />}
          {/* phone: straight after the advice (order-first); desktop: under the odds, where the column has room */}
          {route}
          {table && <div className="lg:hidden">{table}</div>}
        </div>
      </div>

      <footer className="mt-6 border-t border-rule pt-3 text-xs leading-relaxed text-muted">{sources}</footer>
    </main>
  )
}
