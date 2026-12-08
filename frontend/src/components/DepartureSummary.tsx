import { useState } from 'react'
import type { Advice, Option } from '../lib/api'
import { cropName, day, mandiName, num, quintals, rupees, useUi, vehicleName } from '../lib/i18n'
import { weatherSummary } from '../lib/holdWeather'
import { compareArrivals } from '../lib/arrivals'
import { useSpeaker } from '../lib/speech'

type Destination = { name: string; km: number; url: string; est: boolean; approx: boolean }

export default function DepartureSummary({ advice, dest, selected }: {
  advice: Advice; dest: Destination | null
  selected?: { option: Option; price: number; transport: number; net: number; customPrice: boolean; customFare: boolean }
}) {
  const { lang } = useUi()
  const l = (en: string, hi: string) => lang === 'hi' ? hi : en
  const speaker = useSpeaker(lang)
  const [message, setMessage] = useState('')
  const f = advice.facts
  const best = selected?.option ?? f.options?.find(o => o.market === f.best_mandi)
  const centre = !selected && f.action === 'sell_msp' ? f.msp_centre : null
  const qty = f.qty_qtl
  if (!qty || (!best && !centre)) return null
  const destination = dest?.name ?? (centre ? l('Government purchase centre · confirm location', 'सरकारी क्रय केंद्र · जगह की पुष्टि करें') : mandiName(best!.market, lang, advice.names_hi))
  const q = quintals(qty)
  const arrivals = compareArrivals(centre ? undefined : best?.arrivals, qty, lang)
  const title = l('Before you leave', 'निकलने से पहले')
  const when = (f.action === 'hold' || f.action === 'store') && f.hold_weather?.effect !== 'conditional' ? l(`Plan for after ${num(f.hold_days ?? 14)} days. Recheck before departure.`, `${num(f.hold_days ?? 14)} दिन बाद की योजना है। निकलने से पहले दोबारा जाँचें।`) : null
  const rows = [
    [l('Advice date', 'सलाह की तारीख़'), day(f.today, lang, true)],
    [l('Crop and load', 'फ़सल और मात्रा'), cropName(f.crop, lang) + ' · ' + q + l(' qtl', ' क्विंटल')],
    [l('Destination', 'मंज़िल'), destination],
    ...(arrivals ? [[l('Load and arrivals', 'माल और आवक'), [arrivals.summary, arrivals.evidence].filter(Boolean).join(' · ')]] : []),
    ...(dest ? [[l('Distance', 'दूरी'), num(dest.km) + l(' km', ' किमी') + (dest.est ? l(' (estimate)', ' (अनुमान)') : '')]] : []),
    ...(!centre && best ? [
      [l('Vehicle and trips', 'गाड़ी और फेरे'), vehicleName(best.vehicle, lang) + ' · ' + num(best.trips) + l(' trip(s)', ' फेरे')],
      [selected?.customPrice ? l('Your confirmed mandi price', 'आपका पक्का किया भाव') : l('Reported mandi price', 'मंडी का दर्ज भाव'),
        rupees(selected?.price ?? best.modal_price) + l('/qtl', '/क्विंटल') + (selected?.customPrice ? '' : ' · ' + day(best.date, lang, true))],
      ...(selected?.customPrice ? [] : [[l('Price source', 'भाव का स्रोत'),
        best.source === 'ceda' ? 'CEDA Agri Market Data, Ashoka University' : 'Agmarknet via data.gov.in']]),
    ] : []),
    ...(centre ? [[l('Price', 'भाव'), 'MSP ' + rupees(centre.msp) + l('/qtl', '/क्विंटल') + ' · ' + l('Government of India (CCEA)', 'भारत सरकार (CCEA)')]] : []),
    ...(centre && centre.vehicle && f.fleet?.[centre.vehicle] ? [[l('Vehicle and estimated trips','गाड़ी और अनुमानित फेरे'),
      vehicleName(centre.vehicle, lang) + ' · ' + num(Math.ceil(qty / f.fleet[centre.vehicle])) + l(' trip(s)', ' फेरे')]] : []),
    [selected?.customFare ? l('Your whole-load fare', 'आपका पूरे माल का भाड़ा') : l('Estimated whole-load fare', 'पूरे माल का अनुमानित भाड़ा'),
      rupees(selected?.transport ?? (centre ? centre.transport_per_qtl * qty : best!.transport))],
    [l('Estimated take-home at quoted basis', 'दर्ज दर से अनुमानित कमाई'), rupees(selected?.net ?? (centre ? centre.net_per_qtl * qty : best!.net_total))],
  ]
  const checks = [
    arrivals?.warning,
    when,
    f.hold_weather && `${weatherSummary(f.hold_weather, lang)} (${f.hold_weather.source})`,
    centre ? l('Confirm the purchase centre, registration, documents and quality requirements before travelling.', 'निकलने से पहले केंद्र, पंजीकरण, ज़रूरी कागज़ और गुणवत्ता की शर्तें जाँचें।')
      : l('Ask the mandi for the price it will pay for your variety and grade.', 'अपनी किस्म और ग्रेड का भाव मंडी से पूछें।'),
    l('Confirm the fare for the full load with the transporter.', 'पूरे माल का भाड़ा गाड़ी वाले से पक्का करें।'),
    dest?.approx ? l('The route uses an approximate market location. Confirm the gate.', 'मंडी की जगह अनुमानित है। प्रवेश द्वार पूछ लें।') : null,
  ].filter((s): s is string => !!s)
  const body = [l('Mandi Salah · Trip summary', 'मंडी सलाह · यात्रा सार'), ...rows.map(([key, value]) => key + ' — ' + value), ...checks].join('\n')
  // Shared summaries keep the destination and omit the farmer's starting coordinates.
  const sharedRoute = dest ? new URL(dest.url) : null
  sharedRoute?.searchParams.delete('origin')
  const shareText = sharedRoute ? body + '\n' + sharedRoute.toString() : body
  function download() {
    const url = URL.createObjectURL(new Blob(['\uFEFF' + shareText], { type: 'text/plain;charset=utf-8' }))
    const el = document.createElement('a')
    el.href = url
    el.download = 'mandi-salah-' + f.today + '.txt'
    document.body.appendChild(el)
    el.click()
    el.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1500)
  }
  async function share() {
    try {
      if (typeof navigator.share === 'function') {
        await navigator.share({ text: shareText, title })
        setMessage('')
      } else {
        await navigator.clipboard.writeText(shareText)
        setMessage(l('Trip summary copied.', 'यात्रा सार कॉपी हो गया।'))
      }
    } catch (e) { if (!(e instanceof DOMException && e.name === 'AbortError')) setMessage(l('Download the summary to share the file.', 'सार डाउनलोड करके फ़ाइल साझा करें।')) }
  }
  return <details className="departure-summary mt-3 border-t border-lane pt-2">
    <summary className="min-h-11 cursor-pointer content-center font-bold">{title} · {l('Trip summary', 'यात्रा सार')}</summary>
    <p>{l('This copy records the selected costs and destination. Recheck prices before travelling.', 'इस प्रति में चुने गए ख़र्च और मंज़िल हैं। निकलने से पहले भाव फिर पूछें।')}</p>
    <dl className="mt-2 [&>div]:flex [&>div]:flex-wrap [&>div]:justify-between [&>div]:gap-2 [&>div]:border-b [&>div]:border-lane [&>div]:py-2 [&_dd]:font-bold">{rows.map(([name,value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
    <ul className="my-3 list-disc ps-5">{checks.map(c => <li key={c}>{c}</li>)}</ul>
    <div className="mt-3 flex flex-wrap gap-2">
      <button type="button" className="btn btn-primary" onClick={download}>{l('Download for offline use', 'ऑफ़लाइन पढ़ने के लिए डाउनलोड करें')}</button>
      {(typeof navigator.share === 'function' || !!navigator.clipboard) && <button type="button" className="btn btn-line" onClick={share}>{typeof navigator.share === 'function' ? l('Share trip summary', 'यात्रा सार साझा करें') : l('Copy to share', 'साझा करने के लिए कॉपी करें')}</button>}
      {speaker.available && <button type="button" className="btn btn-line" aria-pressed={speaker.speaking}
        onClick={() => speaker.toggle(body)}>{speaker.speaking ? l('Stop reading', 'पढ़ना रोकें') : l('Read aloud', 'सुनें')}</button>}
      {dest && <a className="btn btn-line" href={dest.url} target="_blank" rel="noreferrer">{l('Directions', 'रास्ता देखें')}</a>}
    </div>
    {message && <p role="status">{message}</p>}
  </details>
}
