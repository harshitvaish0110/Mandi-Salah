// The officials' mandi watch: the week's MSP picture on a facility sign, the map, arrival season, reporting, and the
// lists behind them, each downloadable. Every figure is the backend's; the AI only words the brief and picks a list.
import { Suspense, lazy, useEffect, useState, type ReactNode } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'
import ArrivalSeason from '../components/ArrivalSeason'
import AskData from '../components/AskData'
import CropSwitch from '../components/CropSwitch'
import DetailSection from '../components/DetailSection'
import { Loading, Note, Page, Plate, Sign, Title } from '../components/ui'
import { copy } from '../copy/dashboard'
import { getBrief, getChargeSummary, getComplaintSummary, getDashboard, getQuestionSummary, type Brief, type ChargeSummary, type ComplaintSummary, type Dashboard as Data, type QuestionSummary } from '../lib/api'
import { findCrop } from '../lib/crops'
import { startFromAnswer } from '../lib/marketPlan'
import { saveCsv, type Cell } from '../lib/csv'
import { cropName, day, mandiName, num, useUi, type UiLang } from '../lib/i18n'
import { useSceneCrop } from '../lib/theme'

const MarketExplorer = lazy(() => import('../components/MarketExplorer'))
const MandiMap = lazy(() => import('../components/MandiMap'))   // MapLibre loads only on this page

const cropIn = (crop: string, lang: UiLang) => (lang === 'hi' ? cropName(crop, lang) : cropName(crop, lang).toLowerCase())

function Table({ head, children }: { head: [string, 'left' | 'right'][]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="tbl min-w-[42rem]">
        <thead><tr>{head.map(([h, align]) => <th key={h} scope="col" className={align === 'right' ? 'num' : ''}>{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}

// what farmers are asking, all crops: weekly counts of answered questions and the last 7 days by crop, district and
// channel, with one line filled by code (AI-worded only when it passes the number checks); counts only, never words
function Asking({ lang }: { lang: UiLang }) {
  const [s, setS] = useState<QuestionSummary | null>(null)
  useEffect(() => { getQuestionSummary(lang).then(setS).catch(() => {}) }, [lang])
  if (!s) return null
  const t = lang === 'hi'
    ? { h: 'किसान क्या पूछ रहे हैं', lead: 'सभी फ़सलें और सभी माध्यम। सिर्फ़ गिनती: दिन, फ़सल, ज़िला, माध्यम और भाषा; सवाल के शब्द या पूछने वाले की पहचान नहीं रखी जाती।',
        weeks: 'हफ़्ते दर हफ़्ते सवाल', crops: 'पिछले 7 दिन: फ़सल', districts: 'ज़िला', channels: 'माध्यम', unknown: 'पता नहीं',
        by: (b: string) => (b === 'rules' ? 'तय वाक्य, आँकड़े कोड से।' : `AI (${b}) ने शब्द सँवारे; हर आँकड़ा कोड से और जाँचा गया।`) }
    : { h: 'What farmers are asking', lead: 'All crops and channels. Counts only: the day, crop, district, channel and language; never the words of a question or who asked.',
        weeks: 'Questions week by week', crops: 'Last 7 days: crop', districts: 'District', channels: 'Channel', unknown: 'not known',
        by: (b: string) => (b === 'rules' ? 'Fixed sentences; figures from code.' : `Worded by AI (${b}); every figure from code, checked.`) }
  const ch: Record<string, [string, string]> = { web: ['Web app', 'वेब ऐप'], whatsapp: ['WhatsApp', 'WhatsApp'], telegram: ['Telegram', 'Telegram'], sms: ['SMS', 'SMS'], ivr: ['Phone call', 'फ़ोन कॉल'] }
  const weeks = [...s.weekly].reverse()
  const top = Math.max(1, ...weeks.map((w) => w.n))
  const list = (title: string, items: { label: string; n: number }[]) => (
    <div>
      <h3 className="label">{title}</h3>
      <ul className="text-sm">
        {items.slice(0, 5).map((x) => <li key={x.label} className="flex justify-between gap-2 border-b border-lane py-1.5"><span>{x.label}</span><b>{num(x.n)}</b></li>)}
      </ul>
    </div>
  )
  return (
    <DetailSection id="asking-h" title={t.h}>
      <p className="cap mt-0.5 max-w-[80ch]">{t.lead}</p>
      <p className="mt-2 max-w-[70ch] text-[1.0625rem]">{s.line.text}</p>
      <p className="cap mt-0.5">{t.by(s.line.by)}</p>
      <div className="mt-4 grid gap-x-8 gap-y-5 md:grid-cols-[1.4fr_1fr_1fr_1fr]">
        <figure>
          <figcaption className="label">{t.weeks}</figcaption>
          <ol className="mt-1 flex h-28 items-end gap-1.5">
            {weeks.map((w, i) => (
              <li key={w.end} className="flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1" title={`${day(w.start, lang)} – ${day(w.end, lang)}: ${w.n}`}>
                <span className="text-xs font-bold">{num(w.n)}</span>
                <span aria-hidden="true" className={`block w-full rounded-t-[2px] ${i === weeks.length - 1 ? 'bg-reflect' : 'bg-edge'}`}
                      style={{ height: `${Math.max(2, (w.n / top) * 72)}px` }} />
              </li>
            ))}
          </ol>
          <p className="mt-1 flex justify-between whitespace-nowrap text-[0.7rem] text-muted">
            <span>{day(weeks[0].start, lang)}</span><span>{lang === 'hi' ? 'पिछले 7 दिन' : 'last 7 days'}</span>
          </p>
        </figure>
        {list(t.crops, s.crops.map((x) => ({ label: x.key ? (x[lang] ?? x.key) : t.unknown, n: x.n })))}
        {list(t.districts, s.districts.map((x) => ({ label: x.key ? (lang === 'hi' ? x.hi ?? x.key : x.key) : t.unknown, n: x.n })))}
        {list(t.channels, s.channels.map((x) => ({ label: ch[x.key]?.[lang === 'hi' ? 1 : 0] ?? x.key, n: x.n })))}
      </div>
    </DetailSection>
  )
}

// farmers' complaints from the complaint page: counts only (problem, district, day), all crops, from the lasting
// database; hidden where that database isn't set up
function Complaints({ lang }: { lang: UiLang }) {
  const [s, setS] = useState<ComplaintSummary | null>(null)
  useEffect(() => { getComplaintSummary(30).then(setS).catch(() => {}) }, [])
  if (!s) return null
  const t = lang === 'hi'
    ? { h: 'किसानों की शिकायतें', lead: (a: string, b: string) => `${a} से ${b} तक, सभी फ़सलें। सिर्फ़ गिनती: समस्या, ज़िला और दिन; किसान के शब्द नहीं रखे जाते।`,
        none: 'इन दिनों कोई शिकायत नहीं आई।', district: 'ज़िला', problem: 'समस्या', n: 'शिकायतें', unknown: 'ज़िला नहीं बताया' }
    : { h: 'Farmers’ complaints', lead: (a: string, b: string) => `${a} to ${b}, all crops. Counts only: the problem, the district and the day; the farmer’s words are never kept.`,
        none: 'No complaints in these days.', district: 'District', problem: 'Problem', n: 'Complaints', unknown: 'no district given' }
  const label = (k: string) => s.labels[k]?.[lang] ?? k
  const top = Math.max(1, ...s.by_problem.map((x) => x.n))
  return (
    <DetailSection id="cmp-h" title={t.h} count={s.total}>
      <p className="cap mt-0.5 pb-3">{t.lead(day(s.since, lang), day(s.today, lang))}</p>
      {s.total === 0 ? <p className="cap">{t.none}</p> : (
        <div className="grid gap-x-8 gap-y-4 md:grid-cols-2">
          <ul>
            {s.by_problem.map((x) => (
              <li key={x.problem} className="py-1.5">
                <span className="flex justify-between gap-2 text-sm"><span>{label(x.problem)}</span><b>{num(x.n)}</b></span>
                <span aria-hidden="true" className="mt-1 block h-2 rounded-full bg-lane">
                  <span className="block h-2 rounded-full bg-reflect" style={{ width: `${(x.n / top) * 100}%` }} />
                </span>
              </li>
            ))}
          </ul>
          <table className="tbl">
            <thead><tr><th scope="col">{t.district}</th><th scope="col">{t.problem}</th><th scope="col" className="num">{t.n}</th></tr></thead>
            <tbody>
              {s.by_district.slice(0, 8).map((x) => (
                <tr key={`${x.district}-${x.problem}`}>
                  <th scope="row">{x.district ? (lang === 'hi' ? x.hi : x.district) : <span className="font-normal text-muted">{t.unknown}</span>}</th>
                  <td>{label(x.problem)}</td>
                  <td className="num font-bold">{num(x.n)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </DetailSection>
  )
}

// charges on the sale slips farmers chose to share from the slip check (counts and rates only, never an amount or who):
// mandis whose slips took money off the farmer come first, and farmers' median charges sit beside the ones our sums
// assume. Farmer-shared and not verified; the assumed charges change only when a person updates them.
function Charges({ lang }: { lang: UiLang }) {
  const [s, setS] = useState<ChargeSummary | null>(null)
  useEffect(() => { getChargeSummary(30).then(setS).catch(() => {}) }, [])
  if (!s) return null
  const hi = lang === 'hi'
  const t = hi
    ? { h: 'किसानों की पर्चियों में कटौती', lead: (a: string, b: string) => `${a} से ${b} तक, पर्ची जाँच के बाद किसानों की भेजी पर्चियाँ। सिर्फ़ मंडी, फ़सल, तारीख़, कटौती की दर और कौन-सी जाँच ग़लत निकली; न फ़ोटो, न नाम, न रक़म। किसानों का भेजा, जाँचा नहीं गया।`,
        none: 'अभी तक कोई पर्ची नहीं भेजी गई। किसान पर्ची जाँच के बाद भेजते हैं:', slip: 'पर्ची जाँच →',
        mandi: 'मंडी', slips: 'पर्चियाँ', more: 'ज़्यादा कटा', below: 'मंडी भाव से कम', commission: 'आढ़त', labour: 'पल्लेदारी /क्विं.', weighing: 'तौलाई /क्विं.',
        paid: (n: number) => (n === 1 ? '1 पर्ची से' : `${num(n)} पर्चियों का मध्य`), usual: (x: string) => `हमारा अनुमान ${x}`,
        rule: 'हमारे हिसाब में ये अनुमानित दरें हैं; इन्हें कोई व्यक्ति ही बदलता है, किसानों की पर्चियाँ अपने-आप नहीं। “ज़्यादा कटा”: पर्ची का हिसाब किसान के ख़िलाफ़ कम निकला, या कोई कटौती हमारी अनुमानित दर से ऊपर थी।' }
    : { h: 'Charges on farmers’ slips', lead: (a: string, b: string) => `${a} to ${b}: slips farmers shared after checking them. Only the mandi, crop, date, each charge as a rate and which checks failed; never the photo, a name or an amount. Farmer-shared, not verified.`,
        none: 'No slips shared yet. Farmers share them after the slip check:', slip: 'Slip check →',
        mandi: 'Mandi', slips: 'Slips', more: 'Charged more', below: 'Under the mandi’s rate', commission: 'Commission', labour: 'Labour /qtl', weighing: 'Weighing /qtl',
        paid: (n: number) => (n === 1 ? 'from 1 slip' : `median of ${num(n)} slips`), usual: (x: string) => `we assume ${x}`,
        rule: 'Our sums use estimated charges; a person changes them, never the shared slips by themselves. “Charged more”: the slip’s own sums came out short for the farmer, or a charge sat above our assumed rate.' }
  const pct = (x: number | null) => (x == null ? '–' : `${x.toLocaleString(hi ? 'hi-IN' : 'en-IN', { maximumFractionDigits: 1 })}%`)
  const rs = (x: number | null) => (x == null ? '–' : `₹${x.toLocaleString(hi ? 'hi-IN' : 'en-IN', { maximumFractionDigits: 1 })}`)
  const cols = [['commission_pct', t.commission, pct], ['labour_per_qtl', t.labour, rs], ['weighing_per_qtl', t.weighing, rs]] as const
  return (
    <DetailSection id="chg-h" title={t.h} count={s.total}>
      <p className="cap mt-0.5 max-w-[80ch] pb-3">{t.lead(day(s.since, lang), day(s.today, lang))}</p>
      {s.total === 0 ? <p className="cap">{t.none} <Link to="/slip" className="link">{t.slip}</Link></p> : (
        <>
          <ul className="grid gap-3 sm:grid-cols-3">
            {cols.map(([k, label, f]) => (
              <li key={k} className="panel p-3">
                <span className="label">{label}</span>
                <b className="block text-xl tabular-nums">{f(s.overall[k].median)}</b>
                <span className="cap">{t.paid(s.overall[k].n)} · {t.usual(f(s.overall[k].usual))}</span>
              </li>
            ))}
          </ul>
          <p className="cap mt-2 pb-3">{s.assumed && <Plate assumed>{hi ? 'अनुमान' : 'assumed'}</Plate>} {t.rule}</p>
          <Table head={[[t.mandi, 'left'], [t.slips, 'right'], [t.more, 'right'], [t.below, 'right'], ...cols.map(([, l]) => [l, 'right'] as [string, 'right'])]}>
            {s.mandis.slice(0, 10).map((m) => (
              <tr key={m.mandi}>
                <th scope="row">{hi ? m.mandi_hi : mandiName(m.mandi, lang, {})} <span className="font-normal text-muted">{hi ? m.district_hi : m.district}</span></th>
                <td className="num">{num(m.n)}</td>
                <td className={`num font-bold ${m.charged_more ? 'text-stop' : ''}`}>{num(m.charged_more)}</td>
                <td className={`num ${m.below_report ? 'font-bold text-caution' : ''}`}>{num(m.below_report)}</td>
                {cols.map(([k, , f]) => <td key={k} className="num">{f(m[k])}</td>)}
              </tr>
            ))}
          </Table>
        </>
      )}
    </DetailSection>
  )
}

export default function Dashboard() {
  const { lang } = useUi()
  const c = copy[lang]
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const exploring = params.get('view') === 'markets'
  const navigate = useNavigate()
  const crop = findCrop(params.get('crop'))?.key ?? 'paddy'
  useSceneCrop(crop)
  const [d, setD] = useState<Data | null>(null)
  const [error, setError] = useState('')
  const [open, setOpen] = useState<Record<string, boolean>>({})
  const [brief, setBrief] = useState<(Brief & { key: string }) | null>(null)

  useEffect(() => {
    let live = true
    getDashboard(crop).then((x) => { if (live) { setD(x); setError('') } })
      .catch((e: Error) => { if (live) setError(e.message) })
    return () => { live = false }
  }, [crop])
  // the brief loads after the page (one LLM rewording and its check, cached for the day); a failure just hides it
  useEffect(() => {
    let live = true
    if (exploring) return
    const key = `${crop}-${lang}`
    getBrief(crop, lang).then((b) => live && setBrief({ ...b, key }))
      .catch(() => live && setBrief({ key, text: '', by: '', since: '', today: '' }))
    return () => { live = false }
  }, [crop, lang, exploring])

  if (error && !d) return <Page wide><Note kind="stop" role="alert">{error}</Note></Page>
  if (!d) return <Page wide busy><Loading>{c.loading}</Loading></Page>

  const m = (s: string) => mandiName(s, lang, d.names_hi)
  const mandiHref = (x: string) => `/mandi/${encodeURIComponent(x)}?crop=${d.crop}`
  const open_ = (x: string) => <Link to={mandiHref(x)} className="link">{m(x)}</Link>
  const name = cropIn(d.crop, lang)
  const s = d.msp
  const shown = <T,>(key: string, list: T[]) => (open[`${d.crop}-${key}`] ? list : list.slice(0, 15))
  const more = (key: string, n: number) => n > 15 && !open[`${d.crop}-${key}`] && (
    <button type="button" onClick={() => setOpen({ ...open, [`${d.crop}-${key}`]: true })} className="btn btn-line mt-3">{c.showAll(n)}</button>
  )
  const download = (title: string, key: string, rows: () => Cell[][]) => (
    <button type="button" aria-label={`${c.csv}: ${title}`} onClick={() => saveCsv(`mandi-salah-${d.crop}-${key}-${d.today}.csv`, rows())}
            className="btn btn-line btn-sm mb-3">{c.csv}</button>
  )
  const near = (u: Data['unusual'][number]) => [m(u.market), u.district, u.variety, u.date, Math.round(u.modal_price),
                                                Math.round(u.nearby_median), u.scope === 'up' ? c.upWide : u.peers]
  const draft = (kind: 'below' | 'low', market: string, date: string, variety: string | null) => (
    <Link to={`/notice?${new URLSearchParams({ crop: d.crop, kind, market, day: date, variety: variety ?? '' })}`}
          aria-label={c.noticeFor(m(market))} className="link">{c.notice}</Link>
  )
  const arrival = d.arrivals?.[d.crop]
  const loading = d.crop !== crop
  const briefHere = brief?.key === `${crop}-${lang}`
  const buying = s.has_msp && s.buying_open

  if (exploring) {
    const hi = lang === 'hi'
    return <Page wide>
      <Title sub={hi ? 'जगह और मात्रा से दूरी, भाव और हाथ में आने वाली रकम की तुलना करें।' : 'Compare reported prices, travel distance and take-home for your load.'}>
        {hi ? 'मंडियाँ खोजें' : 'Find a mandi'}
      </Title>
      <Link className="link mb-3 inline-flex min-h-11 items-center" to={'/dashboard?crop=' + crop}>
        {hi ? 'मंडी भाव के सार पर जाएँ' : 'Back to market overview'}
      </Link>
      <CropSwitch crop={crop} onChange={nextCrop => {
        const next = new URLSearchParams(params)
        next.set('crop', nextCrop)
        next.delete('class')
        next.delete('buyer')
        const start = location.state?.marketStart ?? (location.state?.marketAdvice ? startFromAnswer(location.state.marketAdvice) : null)
        setParams(next, { state: start ? { marketStart: { ...start, variety: '', storage_exposure: null } } : null })
      }} />
      {error ? <Note kind="stop" role="alert">{error}</Note> : loading ? <Loading>{c.loading}</Loading> : (
        <Suspense fallback={<Loading>{c.loading}</Loading>}>
          <MarketExplorer key={crop} data={d} renderMap={(points, nameOf, openMarket) => (
            <Suspense fallback={<Loading>{c.mapLoading}</Loading>}>
              <MandiMap points={points} name={nameOf} onOpen={openMarket}
                label={{ below: c.mapBelow, low: c.mapLow, check: c.mapCheck, reported: c.mapReported,
                  region: c.mapRegion(name), price: (price, date) => date ? c.mapPrice(price, date) : (hi ? 'सरकारी ख़रीद का भाव' : 'Government procurement price'),
                  open: c.mapOpen, tap: c.mapTap, loading: c.mapLoading, failed: c.mapFailed }} />
            </Suspense>
          )} />
        </Suspense>
      )}
    </Page>
  }

  return (
    <Page wide>
      <Title sub={c.lead(d)}>{c.h1}</Title>
      <CropSwitch crop={crop} onChange={(x) => setParams(x === 'paddy' ? {} : { crop: x }, { replace: true })} />
      {error && <Note kind="stop" role="alert" className="mt-3">{error}</Note>}

      <div aria-busy={loading} className={`mt-6 flex flex-col gap-10 transition-opacity duration-200 ${loading ? 'opacity-50' : ''}`}>
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)] lg:items-start lg:gap-x-10">
          <div className="flex flex-col gap-6">
            <Sign tone={buying ? 'blue' : 'quiet'} arrive={d.crop} aria-labelledby="week-h" className="!px-6 !py-5">
              <h2 id="week-h" className={`text-[0.8125rem] font-bold ${buying ? 'text-facility-ink' : 'text-muted'}`}>
                {s.has_msp ? `MSP ${s.season ?? ''}` : lang === 'hi' ? 'MSP नहीं' : 'No MSP'} · {cropName(d.crop, lang)}
              </h2>
              <p className="mt-2 text-[1.25rem] font-semibold leading-snug [&_b]:font-extrabold">
                {s.has_msp ? (s.buying_open ? c.open(s, name) : c.closed(s, name)) : c.noMsp(s, name)}
              </p>
              <p className="mt-3 text-[1.0625rem] leading-snug [&_b]:font-extrabold">{c.lowLine(d.low.length, new Set(d.low.map((x) => x.market)).size)}</p>
              <p className={`mt-3 max-w-[66ch] text-sm ${buying ? 'text-facility-ink' : 'text-muted'}`}>
                {s.has_msp && !s.buying_open ? `${c.closedNote} ` : ''}{c.caveat}
              </p>
              <p className="mt-3"><Plate>{lang === 'hi' ? 'भाव' : 'Prices'}: {d.source}{d.latest_price_date ? `, ${day(d.latest_price_date, lang, true)}` : ''}</Plate></p>
            </Sign>

            <div className="panel divide-y divide-lane">
              {!(briefHere && !brief.text) && (
                <DetailSection id="brief-h" title={c.brief}>
                  {briefHere ? <>
                    <p lang={lang} className="max-w-[70ch] text-[1.0625rem] leading-relaxed">{brief.text}</p>
                    <p className="cap mt-1.5">{c.briefBy(brief.by)}</p>
                  </> : <Loading>{c.briefLoading}</Loading>}
                </DetailSection>
              )}
              <AskData />
            </div>
          </div>

          <section aria-labelledby="map-h">
            <h2 id="map-h" className="h-sec pb-2">{c.map(name)}</h2>
            <Suspense fallback={<div className="h-80 w-full rounded-[10px] border-[1.5px] border-lane bg-asphalt-2 p-3 lg:h-[30rem]"><Loading>{c.mapLoading}</Loading></div>}>
              <MandiMap points={d.map} name={m} onOpen={(x) => navigate(mandiHref(x))}
                        label={{ below: c.mapBelow, low: c.mapLow, check: c.mapCheck, reported: c.mapReported, region: c.mapRegion(name),
                                 price: c.mapPrice, open: c.mapOpen, tap: c.mapTap, loading: c.mapLoading, failed: c.mapFailed }} />
            </Suspense>
            <ul className="flex flex-col gap-1.5 pt-2.5 text-[0.8125rem] text-muted">
              <li className="flex items-start gap-2"><i aria-hidden="true" className="mt-[3px] inline-block size-3 shrink-0 bg-stop-fill" />{c.legendLow(buying)}</li>
              <li className="flex items-center gap-2"><i aria-hidden="true" className="inline-block size-3 shrink-0 rotate-45 scale-[0.8] bg-beacon" />{c.legendCheck}</li>
              <li className="flex items-center gap-2"><i aria-hidden="true" className="inline-block size-2.5 shrink-0 border-[2px] border-paper bg-ink" />{c.legendReported}</li>
            </ul>
            <Link to={'/dashboard?view=markets&crop=' + d.crop} className="link mt-1 inline-flex min-h-11 items-center">
              {lang === 'hi' ? 'दूरी और भाव से मंडियाँ खोजें' : 'Find mandis by distance and price'}
            </Link>
          </section>
        </div>

        <div className="panel min-w-0 divide-y divide-lane">
          <DetailSection id="arr-h" title={c.arrivals}>
            {arrival ? <>
              <p className="cap mt-0.5 pb-3">{c.arrivalsLead}</p>
              <ArrivalSeason crop={d.crop} s={arrival} namesHi={d.names_hi} />
            </> : <p className="cap mt-1">{c.noArrivals(name)}</p>}
          </DetailSection>

          <DetailSection id="rep-h" title={c.reporting(name)}>
            <ol className="grid grid-cols-3 gap-1.5 sm:grid-cols-7 sm:gap-2.5">
              {d.reporting.map((r) => (
                <li key={r.date} className={`flex min-h-[5.25rem] flex-col justify-between rounded-[8px] p-2 ${r.collected
                  ? 'border-[1.5px] border-lane bg-asphalt-2' : 'border-[1.5px] border-dashed border-edge'}`}>
                  <span className="text-[1.5rem] font-extrabold leading-none">{Number(r.date.slice(8))}</span>
                  <span className="text-xs leading-tight">
                    {r.collected ? <><b className="text-sm">{r.crops[d.crop] ?? 0}</b> <span className="text-muted">{c.of(r.mandis)}</span></>
                      : <span className="text-muted">{r.date === d.today ? c.notYet : c.notCollected}</span>}
                  </span>
                </li>
              ))}
            </ol>
            {d.reporting.some((r) => !r.collected && r.date !== d.today) && <p className="cap mt-2">{c.notCollectedNote}</p>}
          </DetailSection>

          {buying && (
            <DetailSection id="below-h" title={c.below} count={d.below_msp.length}>
              {d.below_msp.length > 0 && download(c.below, 'below-msp', () => [
                [c.mandi, c.district, c.variety, c.date, c.price, 'MSP', c.short, c.pctCol, c.until],
                ...d.below_msp.map((b) => [m(b.market), b.district, b.variety, b.date, Math.round(b.modal_price), b.msp,
                                           Math.round(b.gap), b.pct_below, b.buying_until])])}
              <div className="pt-2">
                {d.below_msp.length === 0 ? <p className="cap">{c.none}</p> : (
                  <Table head={[[c.mandi, 'left'], [c.district, 'left'], [c.date, 'left'], [c.price, 'right'], [c.short, 'right'], [c.until, 'right'], [c.notice, 'right']]}>
                    {shown('below', d.below_msp).map((b) => (
                      <tr key={`${b.market}-${b.date}-${b.variety}`}>
                        <th scope="row">{open_(b.market)}{b.variety && <span className="block text-xs font-normal text-muted">{b.variety}</span>}</th>
                        <td className="text-muted">{b.district}</td>
                        <td>{day(b.date, lang)}</td>
                        <td className="num">{num(b.modal_price)}</td>
                        <td className="num whitespace-nowrap font-bold text-stop">−{num(b.gap)} <span className="font-normal text-muted">({b.pct_below}%)</span></td>
                        <td className="num text-muted">{b.buying_until && day(b.buying_until, lang, true)}</td>
                        <td className="num">{draft('below', b.market, b.date, b.variety)}</td>
                      </tr>
                    ))}
                  </Table>
                )}
                {more('below', d.below_msp.length)}
              </div>
            </DetailSection>
          )}

          <DetailSection id="low-h" title={c.low} count={d.low.length}>
            {d.low.length > 0 && download(c.low, 'low-price', () => [
              [c.mandi, c.district, c.variety, c.date, c.price, c.nearby, c.peers, c.lowBy, c.pctCol],
              ...d.low.map((u) => [...near(u), Math.round(u.gap), u.pct_below])])}
            <p className="cap mt-0.5 pb-2">{c.lowLead}</p>
            {d.low.length === 0 ? <p className="cap">{c.none}</p> : (
              <Table head={[[c.mandi, 'left'], [c.date, 'left'], [c.price, 'right'], [c.nearby, 'right'], [c.lowBy, 'right'], [c.notice, 'right']]}>
                {shown('low', d.low).map((u) => (
                  <tr key={`${u.market}-${u.date}-${u.variety}-${u.modal_price}`}>
                    <th scope="row">{open_(u.market)} <span className="font-normal text-muted">{u.district}</span>
                      <span className="block text-xs font-normal text-muted">{u.variety}</span></th>
                    <td>{day(u.date, lang)}</td>
                    <td className="num">{num(u.modal_price)}</td>
                    <td className="num text-muted">{num(u.nearby_median)} <span className="text-xs">({u.peers})</span></td>
                    <td className="num whitespace-nowrap font-bold text-stop">−{num(u.gap)} <span className="font-normal text-muted">({u.pct_below}%)</span></td>
                    <td className="num">{draft('low', u.market, u.date, u.variety)}</td>
                  </tr>
                ))}
              </Table>
            )}
            {more('low', d.low.length)}
          </DetailSection>

          <DetailSection id="odd-h" title={c.unusual} count={d.unusual.length}>
            {d.unusual.length > 0 && download(c.unusual, 'prices-to-check', () => [
              [c.mandi, c.district, c.variety, c.date, c.price, c.nearby, c.peers, c.times],
              ...d.unusual.map((u) => [...near(u), Number(u.ratio.toFixed(2))])])}
            <p className="cap mt-0.5 max-w-[90ch] pb-2">{c.unusualLead}</p>
            {d.unusual.length === 0 ? <p className="cap">{c.none}</p> : (
              <Table head={[[c.mandi, 'left'], [c.date, 'left'], [c.price, 'right'], [c.nearby, 'right'], [c.times, 'right']]}>
                {shown('odd', d.unusual).map((u) => (
                  <tr key={`${u.market}-${u.date}-${u.variety}-${u.modal_price}`}>
                    <th scope="row">{open_(u.market)} <span className="font-normal text-muted">{u.district}</span>
                      <span className="block text-xs font-normal text-muted">{u.variety}</span></th>
                    <td>{day(u.date, lang)}</td>
                    <td className="num">{num(u.modal_price)}</td>
                    <td className="num text-muted">{num(u.nearby_median)} <span className="text-xs">({u.scope === 'up' ? c.upWide : u.peers})</span></td>
                    <td className="num font-bold text-caution">×{u.ratio.toFixed(2)}</td>
                  </tr>
                ))}
              </Table>
            )}
            {more('odd', d.unusual.length)}
          </DetailSection>

          <Asking lang={lang} />
          <Complaints lang={lang} />
          <Charges lang={lang} />
        </div>
      </div>

      <footer className="mt-12 flex flex-wrap gap-1.5 border-t border-lane pt-4">
        <Plate>{lang === 'hi' ? 'भाव' : 'Prices'}: {d.source}</Plate>
        <Plate>MSP: Government of India (CCEA), UP procurement windows as announced</Plate>
        {arrival && <Plate>{lang === 'hi' ? 'आवक इतिहास' : 'Arrival history'}: CEDA Agri Market Data, Ashoka University</Plate>}
      </footer>
    </Page>
  )
}
