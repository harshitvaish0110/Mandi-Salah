import type { Option } from './api'
import { day, quintals, type UiLang } from './i18n'

export function compareArrivals(arrivals: Option['arrivals'], qty: number | undefined, lang: UiLang) {
  if (arrivals === undefined || !qty) return null
  const hi = lang === 'hi'
  if (arrivals === null) return {
    summary: hi ? 'तुलना के लिए हाल की आवक के पर्याप्त आँकड़े उपलब्ध नहीं हैं।' : 'Comparable recent arrivals are unavailable for this mandi.',
  }
  const load = quintals(qty), typical = quintals(arrivals.typical_qtl)
  const product = arrivals.reported_product?.[lang]
  const label = product ? ` (${product})` : ''
  const dates = day(arrivals.first_date, lang, arrivals.first_date.slice(0, 4) !== arrivals.last_date.slice(0, 4))
    + ' – ' + day(arrivals.last_date, lang, true)
  return {
    summary: hi ? `आपका माल ${load} क्विंटल · सामान्य दर्ज आवक${label} ${typical} क्विंटल/दिन`
      : `Your load ${load} qtl · typical reported arrivals${label} ${typical} qtl/day`,
    evidence: hi ? `${dates} · ${arrivals.days} दिनों की दर्ज आवक का मध्य मान · ${arrivals.source}`
      : `${dates} · median of ${arrivals.days} reported days · ${arrivals.source}`,
    note: hi ? 'आवक मंडी में पहुँचे माल की दर्ज मात्रा है। खरीदार की माँग अलग हो सकती है।'
      : 'Arrivals measure recorded deliveries. Buyer demand can differ.',
    warning: arrivals.above_typical ? (hi ? 'आपका माल दर्ज आवक से अधिक है। निकलने से पहले खरीदार से पूरी मात्रा की पुष्टि करें।'
      : 'Your load exceeds typical reported arrivals. Confirm a buyer for the full load before travelling.') : undefined,
  }
}
