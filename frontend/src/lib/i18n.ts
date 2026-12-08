// Interface strings (English first, Hindi toggle). The farmer's answer itself comes from the backend templates.
import { createContext, useContext } from 'react'
import { findCrop } from './crops'

export type UiLang = 'en' | 'hi'

const MONTHS_HI = ['जनवरी', 'फ़रवरी', 'मार्च', 'अप्रैल', 'मई', 'जून', 'जुलाई', 'अगस्त', 'सितंबर', 'अक्टूबर', 'नवंबर', 'दिसंबर']
const VEHICLES: Record<string, [string, string]> = {
  tractor_trolley: ['tractor-trolley', 'ट्रैक्टर-ट्रॉली'], pickup: ['pickup', 'पिकअप'], truck: ['truck', 'ट्रक'],
}

export const T = {
  en: {
    compareCosts: 'Compare mandis and transport costs', priceOutlook: 'Price outlook and odds of waiting',
    gantry: 'Take-home at each mandi', gantrySub: (q: string) => `For your ${q} quintals, after transport and mandi charges, best first.`,
    rank: 'Rank', destination: 'Mandi', keptHead: 'Kept a quintal', kept: 'a quintal kept', advised: 'advised',
    legendRoad: 'road distance measured', legendEst: 'road distance estimated', legendStale: 'price more than 3 days old',
    older: 'older price', charges: 'trip and charges', toward: (c: string) => `lies ${c}`,
    outlook: (n: number, m: string) => `The next ${n} days at ${m}`, outlookSub: 'Likely price, ₹ a quintal; the band under each stone is the range expected that day.',
    reported: 'Reported', windowDays: (a: string, b: string) => a === b ? `Sell window: ${a}` : `Sell window: ${a} to ${b}`,
    inWindow: 'in the sell window', likelyRange: 'likely range',
    oddsTitle: (n: number) => `If you wait ${n} days`, sources: 'Sources', madeBy: 'AI read the words; code did every sum',
    youKeep: 'You keep',
    youAsked: 'You asked', realData: 'real prices',
    alsoAsked: 'You also asked about', openAlso: 'Open this answer', alsoHowMuch: 'How much? (quintal)', alsoGet: 'Get advice',
    rebuilt: 'Worked out again with the latest prices: the saved answer was cleared when the server restarted.',
    dialectFallback: 'Some Awadhi or Bhojpuri words were heard, but not enough to be sure which, so the answer is in Hindi. Pick your dialect above.',
    inYourLanguage: 'The answer in your language', fullAnswer: 'Full answer, as sent on WhatsApp and SMS',
    reviewPending: 'Awadhi and Bhojpuri wording is awaiting review by a native speaker.',
    weekdays: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'],
    nextDays: (n: number, m: string) => `Next ${n} days at ${m}`,
    likely: 'likely price, ₹ a quintal',
    sellWindow: 'sell window', today: 'today', actual: 'actual price', range: 'range on day',
    noOutlook: 'Not enough price history here for an outlook yet, so this advice uses current prices only.',
    mandi: 'Mandi', price: 'Price', takeHome: 'Take-home', perQtl: 'a quintal', km: 'km', est: 'estimated',
    checkPrice: 'check this price', notAdvised: 'not advised: price far out of line', assumed: 'assumed', checkPriceNote:
      'This mandi’s price is far out of line with its neighbours. It may be a data-entry slip: confirm it before you travel.',
    source: 'Price', costs: 'Transport and mandi charges', history: 'Outlook history',
    msp: 'MSP', noMsp: (c: string) => `${c} has no MSP.`,
    listen: 'Listen', stop: 'Stop',
    routeTo: (m: string) => `Road to ${m}`,
    byRoad: (km: string, est: boolean) => est ? `about ${km} km (estimated)` : `${km} km by road`,
    routeRegion: (a: string, b: string) => `Map of the road from ${a} to ${b}`,
    directions: 'Directions in Google Maps',
    straightNote: 'Straight line: the road route could not be loaded.',
    mapLoading: 'Loading the map…',
    mapFailed: 'The map could not load on this connection. The Google Maps button below still works.',
    approxNote: 'This mandi is marked at its district centre; Google Maps looks it up by name.',
    saveMine: 'Save as My Mandi', savedMine: 'Saved: open My Mandi →',
    askAgain: 'Ask another question', loading: 'Working it out…', notFound: 'We could not find this answer.',
    comparedOn: 'Prices compared on', yourVariety: 'Your variety', anyVariety: 'Not sure / any',
    notInFeed: ' (no separate price)',
    loadTitle: 'Try another load or vehicle', load: 'Load', quintals: 'quintals', vehicle: 'Vehicle',
    cheapest: 'Cheapest for the load', perTrip: (n: string) => `${n} qtl a trip`,
    recompute: 'Work it out again', recomputing: 'Working out…',
    loadHint: 'Transport is paid per trip: a few quintals over a full load means one more trip, and can change the best mandi.',
    tripTitle: 'Your own transport cost',
    tripOurs: (rs: string, mandi: string, km: string) => `We estimated ${rs} to take this load to ${mandi} (${km} km). If you pay a different amount, enter it: every mandi is worked out again at your rate.`,
    tripYours: (rs: string, mandi: string, ours: string) => `Worked out at your cost: ${rs} to ${mandi} (our estimate was ${ours}). Every other trip is costed at the same rate.`,
    tripLabel: 'You pay for the whole load', tripApply: 'Use my cost',
    madeTitle: 'How this answer was made',
    madeRead: (m: string) => `your words read by AI (${m})`, madeRules: 'your words read by our word rules',
    madeHeard: {
      web_voice: 'your voice written down by your browser’s speech recognition',
      whatsapp_voice: 'your voice note written down by AI speech recognition (Whisper)',
      telegram_voice: 'your voice note written down by AI speech recognition (Whisper)',
      ivr: 'your call written down by the phone line’s speech recognition (Twilio)',
    } as Record<string, string>,
    madeWorded: 'wording smoothed by AI, then checked by code: same facts, no number of its own',
    madeTemplate: 'wording from our checked templates',
    madeNumbers: 'every price, distance, cost and date worked out by code from official data',
    fuTitle: 'Ask a follow-up',
    fuHint: 'Change one thing (the crop, the load, the place) and the advice is worked out again. Or ask about this answer: the reply is one of its checked parts, never new text.',
    fuPlaceholder: 'e.g. 60 quintal ho to? · nami kitni chalegi?', fuAsk: 'Ask', fuAsking: 'Asking…',
    fuSpeak: 'Speak your question', fuListening: 'Listening… tap to stop', fuTry: 'Try', fuMicOff: 'The microphone is off. Type instead.',
    fuWhy: 'Why this mandi?', fuMore: (n: number) => `What if it were ${n} quintals?`,
    fuDocs: 'Which documents at the purchase centre?', fuMoisture: 'How much moisture is allowed?', fuOutlook: 'Will the price rise?',
    fuPickedAi: (m: string) => `Picked from this answer’s checked parts by AI (${m}). The AI wrote none of it.`,
    fuPickedRules: 'Picked from this answer’s checked parts by our word rules.',
    varietyMissing: (v: string, crop: string, base: string) => `Mandis near you don't report a separate price for ${v} ${crop}, so this is worked out on the price of ${base} ${crop}. Ask your arhtiya how much more or less ${v} fetches.`,
  },
  hi: {
    compareCosts: 'मंडियों और भाड़े की तुलना', priceOutlook: 'आगे के भाव और रुकने पर फ़ायदे की संभावना',
    gantry: 'हर मंडी में हाथ में कितना', gantrySub: (q: string) => `आपके ${q} क्विंटल पर, भाड़ा और मंडी ख़र्च काटकर, सबसे अच्छी पहले।`,
    rank: 'क्रम', destination: 'मंडी', keptHead: 'प्रति क्विंटल हाथ में', kept: 'प्रति क्विंटल हाथ में', advised: 'सलाह',
    legendRoad: 'सड़क की दूरी नापी हुई', legendEst: 'सड़क की दूरी अनुमानित', legendStale: 'भाव 3 दिन से पुराना',
    older: 'पुराना भाव', charges: 'भाड़ा और ख़र्च', toward: (c: string) => `${c} दिशा में`,
    outlook: (n: number, m: string) => `${m} में अगले ${n} दिन`, outlookSub: 'संभावित भाव, ₹ प्रति क्विंटल; हर पत्थर के नीचे की पट्टी उस दिन का अनुमानित दायरा है।',
    reported: 'आया भाव', windowDays: (a: string, b: string) => a === b ? `बेचने का दिन: ${a}` : `बेचने के दिन: ${a} से ${b}`,
    inWindow: 'बेचने के दिनों में', likelyRange: 'संभावित दायरा',
    oddsTitle: (n: number) => `${n} दिन रुकें तो`, sources: 'स्रोत', madeBy: 'AI ने शब्द पढ़े; हर हिसाब कोड ने किया',
    youKeep: 'हाथ में',
    youAsked: 'आपका सवाल', realData: 'असल भाव',
    alsoAsked: 'आपने यह भी पूछा', openAlso: 'इसका जवाब देखें', alsoHowMuch: 'कितना माल? (क्विंटल)', alsoGet: 'सलाह लें',
    rebuilt: 'सर्वर दोबारा शुरू होने से सहेजा जवाब मिट गया था, इसलिए यह जवाब ताज़ा भाव से फिर निकाला गया है।',
    dialectFallback: 'कुछ अवधी या भोजपुरी शब्द सुने, पर बोली पक्की नहीं हुई, इसलिए जवाब हिंदी में है। ऊपर अपनी बोली चुनें।',
    inYourLanguage: 'आपकी बोली में जवाब', fullAnswer: 'पूरा जवाब, जैसा WhatsApp और SMS पर भेजा',
    reviewPending: 'अवधी और भोजपुरी के शब्दों की जाँच अभी बाकी है।',
    weekdays: ['सोम', 'मंगल', 'बुध', 'गुरु', 'शुक्र', 'शनि', 'रवि'],
    nextDays: (n: number, m: string) => `${m} में अगले ${n} दिन`,
    likely: 'संभावित भाव, ₹ प्रति क्विंटल',
    sellWindow: 'बेचने के दिन', today: 'आज', actual: 'असल भाव', range: 'दायरा, दिन',
    noOutlook: 'यहाँ अनुमान के लिए अभी पर्याप्त पुराने भाव नहीं हैं, इसलिए सलाह आज के भाव पर है।',
    mandi: 'मंडी', price: 'भाव', takeHome: 'हाथ में', perQtl: 'प्रति क्विंटल', km: 'किमी', est: 'अनुमानित',
    checkPrice: 'भाव जाँचें', notAdvised: 'सलाह नहीं: भाव बहुत अलग', assumed: 'अनुमानित', checkPriceNote:
      'इस मंडी का भाव आस-पास की मंडियों से बहुत अलग है। यह लिखने की गलती हो सकती है: जाने से पहले पक्का कर लें।',
    source: 'भाव', costs: 'भाड़ा और मंडी ख़र्च', history: 'पुराने भाव',
    msp: 'MSP', noMsp: (c: string) => `${c} पर MSP नहीं है।`,
    listen: 'सुनें', stop: 'रोकें',
    routeTo: (m: string) => `${m} का रास्ता`,
    byRoad: (km: string, est: boolean) => est ? `लगभग ${km} किमी (अनुमानित)` : `सड़क से ${km} किमी`,
    routeRegion: (a: string, b: string) => `${a} से ${b} तक सड़क का नक्शा`,
    directions: 'Google Maps में रास्ता देखें',
    straightNote: 'सीधी रेखा: सड़क का रास्ता नहीं मिल पाया।',
    mapLoading: 'नक्शा आ रहा है…',
    mapFailed: 'इस नेटवर्क पर नक्शा नहीं खुल पाया। नीचे Google Maps का बटन काम करता है।',
    approxNote: 'नक्शे पर यह मंडी ज़िले के बीच में दिखी है; Google Maps इसे नाम से ढूँढेगा।',
    saveMine: 'मेरी मंडी में सहेजें', savedMine: 'सहेजा गया: मेरी मंडी खोलें →',
    askAgain: 'नया सवाल पूछें', loading: 'हिसाब लग रहा है…', notFound: 'यह जवाब नहीं मिला।',
    comparedOn: 'भाव की तुलना', yourVariety: 'आपकी किस्म', anyVariety: 'पता नहीं / कोई भी',
    notInFeed: ' (अलग भाव नहीं आता)',
    loadTitle: 'दूसरा वज़न या गाड़ी आज़माएँ', load: 'माल', quintals: 'क्विंटल', vehicle: 'गाड़ी',
    cheapest: 'माल के हिसाब से सबसे सस्ती', perTrip: (n: string) => `${n} क्विंटल प्रति फेरा`,
    recompute: 'फिर से हिसाब करें', recomputing: 'हिसाब हो रहा है…',
    loadHint: 'भाड़ा हर फेरे का लगता है: पूरी गाड़ी से कुछ क्विंटल ज़्यादा हों तो एक फेरा और लगता है, और सबसे अच्छी मंडी बदल सकती है।',
    tripTitle: 'आपका अपना भाड़ा',
    tripOurs: (rs: string, mandi: string, km: string) => `इस माल को ${mandi} (${km} किमी) तक ले जाने का भाड़ा हमने ${rs} माना है। आप इससे अलग देते हैं तो लिखें: हर मंडी का हिसाब आपके भाड़े की दर से फिर होगा।`,
    tripYours: (rs: string, mandi: string, ours: string) => `आपके भाड़े से हिसाब: ${mandi} तक ${rs} (हमारा अनुमान ${ours} था)। बाकी हर फेरा इसी दर से जोड़ा है।`,
    tripLabel: 'पूरे माल का आप कितना देते हैं', tripApply: 'मेरे भाड़े से हिसाब करें',
    madeTitle: 'यह जवाब कैसे बना',
    madeRead: (m: string) => `आपके शब्द AI (${m}) ने पढ़े`, madeRules: 'आपके शब्द हमारे शब्द-नियमों ने पढ़े',
    madeHeard: {
      web_voice: 'आपकी आवाज़ ब्राउज़र की बोली-पहचान ने लिखी',
      whatsapp_voice: 'आपका वॉइस नोट AI बोली-पहचान (Whisper) ने लिखा',
      telegram_voice: 'आपका वॉइस नोट AI बोली-पहचान (Whisper) ने लिखा',
      ivr: 'आपकी कॉल फ़ोन लाइन की बोली-पहचान (Twilio) ने लिखी',
    } as Record<string, string>,
    madeWorded: 'शब्द AI ने सँवारे, फिर कोड ने जाँचे: वही तथ्य, कोई अपना अंक नहीं',
    madeTemplate: 'शब्द हमारे जाँचे हुए साँचे से',
    madeNumbers: 'हर भाव, दूरी, ख़र्च और तारीख़ कोड ने सरकारी आँकड़ों से निकाली',
    fuTitle: 'आगे पूछें',
    fuHint: 'एक चीज़ बदलें (फ़सल, माल, जगह) तो सलाह दोबारा निकाली जाती है। या इसी जवाब के बारे में पूछें: जवाब इसके जाँचे हुए हिस्सों में से ही आता है, नया लिखा हुआ नहीं।',
    fuPlaceholder: 'जैसे: 60 क्विंटल हो तो? · नमी कितनी चलेगी?', fuAsk: 'पूछें', fuAsking: 'पूछ रहे हैं…',
    fuSpeak: 'बोलकर पूछें', fuListening: 'सुन रहे हैं… रोकने के लिए दबाएँ', fuTry: 'आज़माएँ', fuMicOff: 'माइक बंद है। लिखकर पूछें।',
    fuWhy: 'यही मंडी क्यों?', fuMore: (n: number) => `${n} क्विंटल हो तो?`,
    fuDocs: 'क्रय केंद्र पर कौन से कागज़ चाहिए?', fuMoisture: 'नमी कितनी चलेगी?', fuOutlook: 'आगे भाव बढ़ेगा?',
    fuPickedAi: (m: string) => `AI (${m}) ने इस जवाब के जाँचे हुए हिस्सों में से चुना। AI ने इसमें कुछ नहीं लिखा।`,
    fuPickedRules: 'हमारे शब्द-नियमों ने इस जवाब के जाँचे हुए हिस्सों में से चुना।',
    varietyMissing: (v: string, crop: string, base: string) => `आस-पास की मंडियाँ ${v} ${crop} का अलग भाव नहीं भेजतीं, इसलिए यह हिसाब ${base} ${crop} के भाव पर है। ${v} पर कितना ज़्यादा या कम मिलता है, आढ़ती से पूछ लें।`,
  },
} as const

export type Strings = (typeof T)['en'] | (typeof T)['hi']

export const UiLangContext = createContext<{ lang: UiLang; setLang: (l: UiLang) => void }>({
  lang: 'en', setLang: () => {},
})
export const useUi = () => {
  const { lang, setLang } = useContext(UiLangContext)
  return { lang, setLang, t: T[lang] as Strings }
}

const inr = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 })
export const rupees = (n: number) => `₹${inr.format(Math.round(n))}`
export const rupeesAndPaise = new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', minimumFractionDigits: 2, maximumFractionDigits: 2, trailingZeroDisplay: 'stripIfInteger',
}).format
export const num = (n: number) => inr.format(Math.round(n))
export const quintals = new Intl.NumberFormat('en-IN', { maximumSignificantDigits: 12 }).format

export function day(iso: string, lang: UiLang, withYear = false) {
  const [y, m, d] = iso.split('-').map(Number)
  if (lang === 'hi') return `${d} ${MONTHS_HI[m - 1]}${withYear ? ` ${y}` : ''}`
  const mon = new Date(Date.UTC(y, m - 1, d)).toLocaleString('en-GB', { month: 'short', timeZone: 'UTC' })
  return `${d} ${mon}${withYear ? ` ${y}` : ''}`
}

export const cropName = (crop: string, lang: UiLang) => findCrop(crop)?.[lang] ?? crop
export const varietyName = (crop: string, v: string, lang: UiLang) =>
  findCrop(crop)?.varieties.find((x) => x.key === v)?.[lang] ?? v
export const vehicleName = (v: string, lang: UiLang) => (VEHICLES[v] ?? [v, v])[lang === 'hi' ? 1 : 0]
export const mandiName = (m: string, lang: UiLang, namesHi: Record<string, string>) =>
  lang === 'hi' && namesHi[m] ? namesHi[m] : m.replace(/\s*APMC$/, '')

export function monthName(month: number, lang: UiLang, short = false) {
  if (lang === 'hi') return MONTHS_HI[month - 1]
  return new Date(Date.UTC(2026, month - 1, 1)).toLocaleString('en-GB', { month: short ? 'short' : 'long', timeZone: 'UTC' })
}
