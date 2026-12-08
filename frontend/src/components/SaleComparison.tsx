import { useState } from 'react'
import { Link } from 'react-router'
import type { Advice, Option } from '../lib/api'
import { cropName, day, mandiName, num, quintals, rupees, useUi } from '../lib/i18n'
import { breakEven, emptyQuote, marketScenario, pickupScenario, type MarketQuote, type PickupQuote } from '../lib/saleComparison'
import DepartureSummary from './DepartureSummary'
import ArrivalComparison from './ArrivalComparison'
import { directions, atDistrictCentre } from '../lib/directions'

function MoneyField({ label, value, onChange, placeholder, min = 0 }: {
  label: string; value: string; onChange: (s: string) => void; placeholder?: string; min?: number
}) {
  return <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{label}<input className="field" type="number" inputMode="decimal" min={min} step="any"
    value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} /></label>
}

export default function SaleComparison({ advice }: { advice: Advice }) {
  const { lang } = useUi()
  const l = (en: string, hi: string) => lang === 'hi' ? hi : en
  const f = advice.facts
  const opts = f.options ?? []
  const qty = f.qty_qtl ?? 0
  const first = opts.find(o => o.market === f.best_mandi) ?? opts[0]
  const alternate = opts.find(o => o.market === f.compare_mandi && o.market !== first?.market)
    ?? opts.find(o => o.market !== first?.market)
  const [market, setMarket] = useState(first?.market ?? '')
  const [against, setAgainst] = useState(alternate?.market ?? 'pickup')
  const [offers, setOffers] = useState<Record<string, MarketQuote>>({})
  const [trader, setTrader] = useState<PickupQuote>({ rate: '', quantity: String(qty), deductions: '',
    payLoading: false, loading: '', payTransport: false, transport: '' })
  if (!qty || !opts.length) return null

  const one = opts.find(o => o.market === market) ?? first
  const other = opts.find(o => o.market === against)
  const m = (o: Option) => mandiName(o.market, lang, advice.names_hi)
  const pickup = against === 'pickup'
  const centre = f.msp.procurement_open ? f.msp_centre : null
  const isCentre = against === 'centre' && !!centre
  const quote = offers[one.market] ?? emptyQuote
  const a = marketScenario(one, qty, quote)
  const b = other ? marketScenario(other, qty, offers[other.market] ?? emptyQuote) : null
  const update = (patch: Partial<MarketQuote>) => setOffers(old => ({ ...old, [one.market]: { ...(old[one.market] ?? emptyQuote), ...patch } }))
  const updateTrader = (patch: Partial<PickupQuote>) => setTrader(old => ({ ...old, ...patch }))
  const farm = pickup ? pickupScenario(trader) : null
  const farmMatches = farm?.qty === qty
  const rivalNet = other ? b?.net : isCentre ? (centre.net_total ?? centre.net_per_qtl * qty) : farmMatches ? farm?.net : undefined
  const threshold = a && rivalNet != null ? breakEven(one, qty, a.transport, rivalNet) : null
  const rival = other ? m(other) : isCentre ? (centre.centre?.name ?? l('Purchase centre', 'क्रय केंद्र')) : l('Village trader', 'गाँव का व्यापारी')
  const rs = (n?: number | null) => n == null ? '—' : rupees(n)
  const qtl = l('qtl', 'क्विंटल')
  const price = (n?: number | null) => n == null ? '—' : rupees(n) + '/' + qtl
  const d = (n: number, est: boolean) => num(n) + l(' km', ' किमी') + (est ? l(' (est.)', ' (अनुमान)') : '')
  const diff = a && rivalNet != null ? a.net - rivalNet : null
  const gapKm = other ? one.road_km - other.road_km : null
  const classParts = one.cls?.split('|')
  const opt = (o: Option) => <option key={o.market} value={o.market}>{m(o)}</option>
  const fields = [
    [l('Take-home for load', 'पूरे माल पर हाथ में'), rs(a?.net), rs(rivalNet)],
    [l('Price per quintal', 'भाव प्रति क्विंटल'), price(a?.price), price(other ? b?.price : isCentre ? centre.msp : farm?.price)],
    [l('Price basis', 'भाव का आधार'), quote.price ? l('Your buyer quote', 'आपका बताया भाव') : day(one.date, lang, true),
      other ? offers[other.market]?.price ? l('Your buyer quote', 'आपका बताया भाव') : day(other.date, lang, true)
        : isCentre ? (f.msp.season ?? day(f.today, lang, true)) : l('Private pickup offer', 'आपका निजी प्रस्ताव')],
    [l('Distance', 'दूरी'), d(one.road_km, one.distance_how === 'estimate'), other ? d(other.road_km, other.distance_how === 'estimate')
      : isCentre ? d(centre.km, true) : l('Farm gate', 'खेत पर')],
    [l('Trips', 'फेरे'), num(one.trips), other ? num(other.trips) : '—'],
    [l('Whole-load fare', 'पूरे माल का भाड़ा'), rs(a?.transport), rs(other ? b?.transport : isCentre ? (centre.transport_total ?? centre.transport_per_qtl * qty) : farm?.transport)],
    [l('Other deductions', 'अन्य कटौती'), rs(a?.charges), rs(other ? b?.charges : isCentre ? 0 : farm?.charges)],
  ]
  return <section id="compare-sales" tabIndex={-1} className="min-w-0 py-3" aria-labelledby="compare-sales-heading">
    <h2 className="h-sec" id="compare-sales-heading">{l('Compare your selling options', 'बेचने के विकल्पों की तुलना')}</h2>
    <p>{cropName(f.crop, lang)} · {quintals(qty)} {qtl}{f.compared && ' · ' + f.compared[lang]}</p>
    <div className="sale-pair my-3 grid gap-3 sm:grid-cols-2">
      <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{l('Mandi to check', 'जिस मंडी का हिसाब देखें')}
        <select className="field" value={one.market} onChange={e => {
          if (against === e.target.value) setAgainst(one.market)
          setMarket(e.target.value)
        }}>{opts.map(opt)}</select>
      </label>
      <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{l('Compare with', 'इससे तुलना करें')}
        <select className="field" value={against} onChange={e => setAgainst(e.target.value)}>{opts.filter(o => o.market !== one.market).map(opt)}
          <option value="pickup">{l('Village trader · farm pickup', 'गाँव का व्यापारी · खेत से उठान')}</option>
          {centre && <option value="centre">{l('Government purchase centre', 'सरकारी क्रय केंद्र')}</option>}
        </select>
      </label>
    </div>

    {pickup && <fieldset className="quote-panel my-3 min-w-0 border-y border-lane py-2">
      <legend>{l('Your private trader offer', 'व्यापारी का निजी प्रस्ताव')}</legend>
      <div className="sale-pair my-3 grid gap-3 sm:grid-cols-2">
        <MoneyField label={l('Trader price (₹/qtl)', 'व्यापारी का भाव (₹/क्विंटल)')} min={0.01} value={trader.rate} onChange={rate => updateTrader({ rate })} />
        <MoneyField label={l('Quantity offered (qtl)', 'प्रस्ताव की मात्रा (क्विंटल)')} min={0.01} value={trader.quantity} onChange={quantity => updateTrader({ quantity })} />
        <MoneyField label={l('Other deductions for load (₹)', 'पूरे माल की अन्य कटौती (₹)')} placeholder="0" value={trader.deductions} onChange={deductions => updateTrader({ deductions })} />
      </div>
      <p>{l('Select any pickup costs you pay. The trader covers the rest.', 'उठान के जो ख़र्च आप देंगे, उन्हें चुनें। बाकी व्यापारी देगा।')}</p>
      {(['loading', 'transport'] as const).map(key => {
        const loading = key === 'loading', flag = loading ? 'payLoading' : 'payTransport'
        return <div className="my-2 flex flex-wrap items-center gap-3" key={key}>
          <label><input type="checkbox" checked={trader[flag]} onChange={e => updateTrader({ [flag]: e.target.checked })} />
            {loading ? l('I pay loading', 'भराई का ख़र्च मैं दूँगा') : l('I pay pickup transport', 'उठान का भाड़ा मैं दूँगा')}</label>
          {trader[flag] && <MoneyField label={loading ? l('My loading cost for load (₹)', 'पूरे माल की भराई (₹)') : l('My pickup fare for load (₹)', 'पूरे माल का उठान भाड़ा (₹)')}
            value={trader[key]} onChange={v => updateTrader({ [key]: v })} />}
        </div>
      })}
      {trader.rate && !farm && <p role="status">{l('Enter a positive price and quantity, and the amount of each cost you pay.', 'सही भाव, मात्रा और जो ख़र्च आप देंगे उसकी रकम भरें।')}</p>}
      {farm && !farmMatches && <p role="status">{l('Use the same quantity on both sides to compare whole-load earnings.', 'पूरे माल की कमाई की तुलना करने के लिए दोनों तरफ़ एक ही मात्रा भरें।')}</p>}
    </fieldset>}

    <details className="quote-panel my-3 min-w-0 border-y border-lane py-2">
      <summary className="min-h-11 cursor-pointer content-center font-bold">{l('Compare a mandi price or fare for the whole load', 'पूरे माल के लिए मंडी के भाव या भाड़े की तुलना करें')}</summary>
      <p>{m(one)} · {num(one.trips)} {l('trip(s)', 'फेरे')}. {l('Your figures apply to this comparison only.', 'आपकी बताई रकम सिर्फ़ इस तुलना में लगेगी।')}</p>
      <div className="sale-pair my-3 grid gap-3 sm:grid-cols-2">
        {one.gross != null && one.commission != null && one.handling != null &&
          <MoneyField label={l('Confirmed price (₹/qtl)', 'पक्का भाव (₹/क्विंटल)')} placeholder={String(Math.round(one.modal_price))} min={0.01} value={quote.price} onChange={v => update({ price: v })} />}
        <MoneyField label={l('Quoted fare (₹)', 'बताया भाड़ा (₹)')} value={quote.fare} onChange={v => update({ fare: v })} />
        <label className="grid min-w-0 content-start gap-1 text-sm font-bold">{l('Fare covers', 'भाड़ा किसका है')}<select className="field" value={quote.basis} onChange={e => update({ basis: e.target.value === 'trip' ? 'trip' : 'load' })}>
          <option value="load">{l('Whole load', 'पूरा माल')}</option><option value="trip">{l('One trip', 'एक फेरा')}</option>
        </select></label>
      </div>
      {!a && <p role="status">{l('Check the quote. Enter a positive price and a fare of zero or more.', 'भाव शून्य से अधिक और भाड़ा शून्य या उससे अधिक भरें।')}</p>}
      {(quote.fare || quote.price) && <button type="button" className="btn btn-line" onClick={() => update(emptyQuote)}>{l('Use reported price and estimated fare', 'दर्ज भाव और अनुमानित भाड़ा लें')}</button>}
    </details>
    {diff != null && <p className="comparison-result my-3 font-bold text-milestone-text" role="status">{Math.abs(diff) < .5 ? l('Estimated take-home is the same.', 'अनुमानित कमाई बराबर है।')
      : l(`${diff > 0 ? m(one) : rival} pays about ${rs(Math.abs(diff))} more for this load.`, `${diff > 0 ? m(one) : rival} पर इस माल से करीब ${rs(Math.abs(diff))} ज़्यादा मिलेंगे।`)}
      {gapKm != null && Math.abs(gapKm) >= .1 && <span className="block font-normal">{l(`${gapKm > 0 ? m(one) : rival} is ${num(Math.abs(gapKm))} km farther.`, `${gapKm > 0 ? m(one) : rival} करीब ${num(Math.abs(gapKm))} किमी दूर है (दूसरे विकल्प से)।`)}</span>}
    </p>}
    <table className="tbl my-4 table-fixed [&_th]:whitespace-normal [&_td]:break-words">
      <caption className="sr-only">{l('Estimated sale comparison for the same load', 'एक ही माल की अनुमानित तुलना')}</caption>
      <thead><tr><th scope="col">{l('For your load', 'आपके माल पर')}</th><th scope="col">{m(one)}</th><th scope="col">{rival}</th></tr></thead>
      <tbody>{fields.map(([label, x, y]) => <tr key={label}><th scope="row">{label}</th><td>{x}</td><td>{y}</td></tr>)}
        {(one.arrivals !== undefined || other?.arrivals !== undefined) && <tr>
          <th scope="row">{l('Load and arrivals', 'माल और आवक')}</th>
          <td><ArrivalComparison arrivals={one.arrivals} qty={qty} planLink /></td>
          <td>{other ? <ArrivalComparison arrivals={other.arrivals} qty={qty} planLink /> : '—'}</td>
        </tr>}
      </tbody>
    </table>
    {isCentre && <p>{l('Centre estimate includes the published allowance where applicable. Confirm registration, quality and acceptance before travelling.', 'लागू भत्ता केंद्र की अनुमानित रकम में शामिल है। निकलने से पहले पंजीकरण, गुणवत्ता और ख़रीद की पुष्टि करें।')}</p>}
    {other && one.date !== other.date && <p className="my-2 font-semibold text-caution">{l('These mandis reported on different dates. Confirm both prices before leaving.', 'दोनों मंडियों ने अलग तारीख़ के भाव भेजे। निकलने से पहले दोनों के भाव पूछें।')}</p>}
    {(one.unusual_price || other?.unusual_price) && <p className="my-2 font-semibold text-caution">{l('An unusually high or low reported price is included. Confirm it with the mandi.', 'तुलना में एक असामान्य भाव है। मंडी से पुष्टि करें।')}</p>}
    {threshold && <div className="my-3 border-y border-lane py-3">
      <h3 className="font-bold">{l('What price should I ask for?', 'मंडी में कितना भाव पूछूँ?')}</h3>
      <p>{l(`Ask ${m(one)} for at least `, `${m(one)} में कम से कम `)}<strong>{price(threshold.match)}</strong>
        {l(` to match ${rival} for this load, after fare and deductions.`, ` माँगें। इस पर भाड़ा और कटौती के बाद ${rival} जितना बचेगा।`)}</p>
      {pickup && classParts?.length === 2 && <Link className="btn btn-line" to="/dashboard/saved" state={{watchOffer: {
        crop: f.crop, district: one.district, market: one.market, variety: classParts[0], grade: classParts[1], minPrice: threshold.beat,
      }}}>{l('Watch for a price that beats this offer', 'इस प्रस्ताव से बेहतर भाव पर नज़र रखें')}</Link>}
    </div>}
    {a && <DepartureSummary key={one.market} advice={advice} selected={{option: one, ...a, customPrice: !!quote.price, customFare: !!quote.fare}}
      dest={f.origin ? { name: m(one), km: one.road_km, est: one.distance_how === 'estimate',
        approx: atDistrictCentre(one), url: directions(f.origin, one) } : null} />}
  </section>
}
