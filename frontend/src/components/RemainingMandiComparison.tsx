import { useEffect, useState, type ReactNode } from 'react'
import { getRemainingMandis, type Option, type RemainingMandis } from '../lib/api'
import { takeHomeDifference, wholeLoadEstimate } from '../lib/buyerConfirmation'
import { day, mandiName, quintals, rupeesAndPaise, useUi, vehicleName } from '../lib/i18n'

type Props = { planId: string; load: number; quantity: number; confirmedNet: number }

function Receipts({ estimate, quantity, confirmedNet, namesHi, children }: {
  estimate: ReturnType<typeof wholeLoadEstimate>; quantity: number; confirmedNet: number; namesHi: Record<string, string>
  children?: ReactNode
}) {
  const { lang } = useUi()
  const l = (en: string, hi: string) => lang === 'hi' ? hi : en
  if (!estimate) return <p role="status">{l('A whole-load estimate is unavailable for this plan.', 'इस योजना के लिए पूरे माल की रकम का अनुमान उपलब्ध नहीं है।')}</p>
  const market = estimate.best && mandiName(estimate.best.market, lang, namesHi)
  return <div className="my-3 rounded-ctl bg-asphalt-2 p-3" aria-live="polite" aria-atomic="true">
    <h3 className="font-bold">{l('Estimated take-home for the whole load', 'पूरे माल पर ख़र्च काटकर अनुमानित कमाई')}</h3>
    <p className="text-xl font-bold tabular-nums text-milestone-text">{rupeesAndPaise(estimate.total)}</p>
    {estimate.best ? <dl className="mt-2 grid gap-1 text-sm">
      <div className="flex flex-wrap justify-between gap-x-3">
        <dt>{l('Confirmed buyers · after your costs', 'तय सौदे · आपका ख़र्च काटकर')}</dt><dd>{rupeesAndPaise(confirmedNet)}</dd>
      </div>
      <div className="flex flex-wrap justify-between gap-x-3">
        <dt>{l(`${quintals(quantity)} qtl at ${market} · after transport and mandi charges`,
          `${market} में ${quintals(quantity)} क्विंटल · भाड़ा और मंडी ख़र्च काटकर`)}</dt><dd>{rupeesAndPaise(estimate.mandiNet)}</dd>
      </div>
      <div className="cap"><dt className="inline">{l('Mandi price reported', 'मंडी भाव की तारीख़')} </dt><dd className="inline">{day(estimate.best.date, lang, true)}</dd></div>
    </dl> : <p className="text-sm">{l('Buyers have confirmed the full load. This is what you keep after the costs you entered.',
      'पूरे माल का सौदा तय है। आपके दर्ज किए गए ख़र्च काटकर इतनी रकम बचती है।')}</p>}
    {children}
  </div>
}

function MandiAlternative({ buyerPlan, load, quote, namesHi }: {
  buyerPlan: number; load: number; quote: RemainingMandis['full_load_mandi']; namesHi: Record<string, string>
}) {
  const { lang } = useUi()
  const l = (en: string, hi: string) => lang === 'hi' ? hi : en
  const difference = quote && takeHomeDifference(buyerPlan, quote.net_total)
  if (!quote || difference == null) return <p className="mt-2 text-sm">{l(
    'A comparable price for selling the full load at one mandi is unavailable.',
    'पूरा माल एक मंडी में बेचने की तुलना के लिए भाव उपलब्ध नहीं है।')}</p>

  const market = mandiName(quote.market, lang, namesHi)
  const amount = rupeesAndPaise(Math.abs(difference))
  let verdict = l('Both plans have the same estimated take-home.', 'दोनों तरीकों में अनुमानित कमाई बराबर है।')
  if (difference > 0) verdict = l(`With confirmed buyers, you keep ${amount} more.`, `तय सौदों के साथ आपको ${amount} ज़्यादा मिलेंगे।`)
  if (difference < 0) verdict = l(`With confirmed buyers, you keep ${amount} less.`, `तय सौदों के साथ आपको ${amount} कम मिलेंगे।`)
  return <div className="mt-3 border-t border-lane pt-3">
    <dl><div className="flex flex-wrap items-baseline justify-between gap-x-3">
      <dt>{l(`All ${quintals(load)} qtl at ${market}`, `पूरे ${quintals(load)} क्विंटल ${market} में`)}</dt>
      <dd className="font-bold tabular-nums">{rupeesAndPaise(quote.net_total)}</dd>
    </div></dl>
    <p className="cap">{l('Best mandi after transport and mandi charges', 'भाड़ा और मंडी ख़र्च काटकर सबसे अच्छी मंडी')} · {day(quote.date, lang, true)}</p>
    <p className="mt-2 font-bold">{verdict}</p>
  </div>
}

function Results({ planId, load, quantity, confirmedNet }: Props) {
  const { lang } = useUi()
  const l = (en: string, hi: string) => lang === 'hi' ? hi : en
  const requested = quantity || load
  const [reply, setReply] = useState<{ planId: string; quantity: number; data: RemainingMandis | null }>()
  // Every successful lookup also prices the full load, including when the last buyer takes the balance.
  const reuseFullQuote = quantity === 0 && reply?.planId === planId && reply.data != null
  const result = reply?.planId === planId && (reuseFullQuote || reply.quantity === requested) ? reply.data : undefined
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (reuseFullQuote) return
    const controller = new AbortController()
    getRemainingMandis(planId, requested, controller.signal)
      .then(data => { if (!controller.signal.aborted) setReply({ planId, quantity: requested, data }) })
      .catch(() => { if (!controller.signal.aborted) setReply({ planId, quantity: requested, data: null }) })
    return () => controller.abort()
  }, [planId, requested, attempt, reuseFullQuote])

  const estimate = quantity === 0 || result ? wholeLoadEstimate(confirmedNet, quantity, result?.options ?? []) : null
  let summary
  if (result === undefined) summary = <p role="status">{l('Checking nearby mandi prices for the comparison…', 'तुलना के लिए आसपास के मंडी भाव देखे जा रहे हैं…')}</p>
  else if (result === null) summary = <p role="status">{l('Couldn’t load the mandi comparison.', 'मंडियों की तुलना लोड नहीं हो सकी।')}{' '}
    <button type="button" className="link" onClick={() => { setReply(undefined); setAttempt(n => n + 1) }}>
      {l('Try again', 'फिर कोशिश करें')}</button></p>
  else if (result.reason === 'no_location') summary = <p role="status">{l('A starting village, district or location is needed to compare trip costs.',
    'भाड़े की तुलना के लिए शुरुआती गाँव, ज़िला या लोकेशन चाहिए।')}</p>
  else if (quantity > 0 && !result.options.length) summary = <p role="status">{l(
    'No comparable recent mandi price is available to estimate take-home for the whole load.',
    'पूरे माल की रकम का अनुमान लगाने के लिए तुलना योग्य हाल का मंडी भाव उपलब्ध नहीं है।')}</p>
  else if (quantity > 0 && result.options.every(row => row.unusual_price)) summary = <p role="status" className="text-caution">{l(
    'All reported prices need checking. A whole-load estimate is unavailable.',
    'सभी दर्ज भावों की जाँच ज़रूरी है। पूरे माल की रकम का अनुमान उपलब्ध नहीं है।')}</p>
  else if (!estimate) summary = <p role="status">{l('A whole-load estimate is unavailable for this plan.', 'इस योजना के लिए पूरे माल की रकम का अनुमान उपलब्ध नहीं है।')}</p>

  return <>{estimate && <Receipts estimate={estimate} quantity={quantity} confirmedNet={confirmedNet} namesHi={result?.names_hi ?? {}}>
    {result && !summary && <MandiAlternative buyerPlan={estimate.total} load={load} quote={result.full_load_mandi} namesHi={result.names_hi} />}
  </Receipts>}{summary}
  {quantity > 0 && <details className="my-3 border-y border-lane" hidden={!result?.options.length}>
    <summary className="min-h-11 cursor-pointer content-center py-2 font-bold">
      {l(`Compare mandis for the remaining ${quintals(quantity)} qtl`, `बाकी ${quintals(quantity)} क्विंटल के लिए मंडियों की तुलना करें`)}
    </summary>
    {result && <div className="pb-3"><MarketRows result={result} quantity={quantity} highest={estimate?.best?.net_total} /></div>}
  </details>}</>
}

function MarketRows({ result, quantity, highest }: { result: RemainingMandis; quantity: number; highest?: number }) {
  const { lang } = useUi()
  const l = (en: string, hi: string) => lang === 'hi' ? hi : en
  const unit = l('qtl', 'क्विंटल')
  return <>
    <h3 className="font-bold">{l(`Estimated take-home for the remaining ${quintals(quantity)} qtl`,
      `बाकी ${quintals(quantity)} क्विंटल पर अनुमानित कमाई`)}</h3>
    {result.compared && <p className="cap">{l('Variety and grade', 'किस्म और ग्रेड')} · {result.compared[lang]}</p>}
    {result.variety_found === false && <p className="text-sm text-caution">{l(
      'Nearby mandis did not report your requested variety. These prices cover the variety shown above.',
      'आसपास की मंडियों ने आपकी बताई किस्म का भाव दर्ज नहीं किया। ये भाव ऊपर दी गई किस्म के हैं।')}</p>}
    <ol className="mt-2 divide-y divide-lane" aria-label={l('Mandis by estimated take-home', 'अनुमानित कमाई के अनुसार मंडियाँ')}>
      {result.options.map(row => {
        const net = rupeesAndPaise(row.net_total)
        return <li key={row.market} className="py-3">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 font-bold">
            <span>{mandiName(row.market, lang, result.names_hi)}</span>
            <span className="tabular-nums">{net}</span>
          </div>
          {!row.unusual_price && highest != null && net === rupeesAndPaise(highest) && <p className="font-semibold text-milestone-text">{l('Highest estimated take-home', 'सबसे अधिक अनुमानित कमाई')}</p>}
          {row.unusual_price && <p className="font-semibold text-caution">{l('Unusual price · confirm with the mandi', 'असामान्य भाव · मंडी से पुष्टि करें')}</p>}
          <p className="text-sm">{l('Transport', 'भाड़ा')} {rupeesAndPaise(row.transport)} · {vehicleName(row.vehicle, lang)} · {row.trips} {l(row.trips === 1 ? 'trip' : 'trips', row.trips === 1 ? 'फेरा' : 'फेरे')}</p>
          <p className="text-sm">{l('Mandi charges', 'मंडी ख़र्च')} {rupeesAndPaise(row.commission + row.handling)}</p>
          <p className="cap">{rupeesAndPaise(row.modal_price)}/{unit} · {day(row.date, lang, true)} · {row.source === 'ceda' ? 'CEDA' : 'Agmarknet'}</p>
        </li>
      })}
    </ol>
  </>
}

export default function RemainingMandiComparison({ planId, load, quantity, confirmedNet, hasBuyers, originalOptions, namesHi }: Props & {
  hasBuyers: boolean; originalOptions?: Option[]; namesHi: Record<string, string>
}) {
  if (hasBuyers) return <Results planId={planId} load={load} quantity={quantity} confirmedNet={confirmedNet} />
  return <Receipts estimate={wholeLoadEstimate(confirmedNet, quantity, originalOptions ?? [])}
    quantity={quantity} confirmedNet={confirmedNet} namesHi={namesHi} />
}
