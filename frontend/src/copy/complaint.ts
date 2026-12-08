import type { ComplaintReply, ComplaintSlip, SlipCheck } from '../lib/api'
import { rupees, type UiLang } from '../lib/i18n'

export const copy = {
  en: {
    h1: 'Report a problem', lead: 'Payment not received, weighed short, crop rejected for moisture, a token problem, an extra fee taken? Say what happened and we tell you who handles it.',
    label: 'What happened?', send: 'Find who handles it', sending: 'Looking…', speak: 'Speak', listening: 'Listening…',
    examples: ['सीतापुर क्रय केंद्र पर 10 दिन से धान का पैसा नहीं आया', 'barabanki mandi me vyapari ne kam tola', 'kray kendra par nami zyada batakar dhan lauta diya', 'आढ़ती ने कमीशन के नाम पर ज़्यादा पैसा काटा'],
    order: 'Contact them in this order', keep: 'Keep ready', call: 'Call', open: 'Open', source: 'Source', hours: 'Hours',
    assumed: 'our assumption: no complaint line of its own was found',
    by: (b: string) => (b === 'rules' ? 'Problem picked by keyword rules.' : b === 'slip' ? 'Problem picked by code from your sale slip’s checks; the offices and numbers come from our checked list.' : `Problem picked by AI (${b}); the offices and numbers come from our checked list.`),
    fromSlip: 'From your sale slip:',
    district: 'Your district', pickDistrict: 'Pick your district', rule: 'The rule',
    counted: 'We don’t forward complaints. Only a count (the kind of problem, the district and the day) reaches officials, never your words.',
    notCounted: 'We don’t forward complaints, and nothing about this one was kept.', back: '← Ask about selling',
    draftH: 'Ready to send', draftLead: 'Fill in the parts in [brackets], then paste it into Jansunwai or a letter to the first office. It stays on this phone.',
    letterH: 'Application', scriptH: 'What to say on the call', copy: 'Copy', copied: 'Copied', share: 'Share', listen: 'Listen', stop: 'Stop',
    madeBy: 'Written by code from your words, the offices above and your checked slip. No AI wrote it, and nothing in it is made up.',
  },
  hi: {
    h1: 'शिकायत बताएँ', lead: 'भुगतान नहीं मिला, कम तौला, नमी बताकर फ़सल लौटाई, टोकन की दिक़्क़त, ज़्यादा पैसा काटा? बताइए क्या हुआ, हम बताएँगे कौन सुनता है।',
    label: 'क्या हुआ?', send: 'कौन सुनेगा, बताइए', sending: 'देख रहे हैं…', speak: 'बोलें', listening: 'सुन रहे हैं…',
    examples: ['सीतापुर क्रय केंद्र पर 10 दिन से धान का पैसा नहीं आया', 'बाराबंकी मंडी में व्यापारी ने कम तौला', 'क्रय केंद्र पर नमी ज़्यादा बताकर धान लौटा दिया', 'आढ़ती ने कमीशन के नाम पर ज़्यादा पैसा काटा'],
    order: 'इसी क्रम में संपर्क करें', keep: 'साथ रखें', call: 'फ़ोन करें', open: 'खोलें', source: 'स्रोत', hours: 'समय',
    assumed: 'हमारा अनुमान: इसकी अपनी शिकायत लाइन नहीं मिली',
    by: (b: string) => (b === 'rules' ? 'समस्या तय शब्दों से पहचानी गई।' : b === 'slip' ? 'समस्या आपकी बिक्री पर्ची की जाँच से कोड ने चुनी; दफ़्तर और नंबर हमारी जाँची सूची से हैं।' : `समस्या AI (${b}) ने पहचानी; दफ़्तर और नंबर हमारी जाँची सूची से हैं।`),
    fromSlip: 'आपकी बिक्री पर्ची से:',
    district: 'आपका ज़िला', pickDistrict: 'ज़िला चुनें', rule: 'नियम',
    counted: 'हम शिकायत आगे नहीं भेजते। अधिकारियों तक सिर्फ़ गिनती (समस्या का प्रकार, ज़िला और दिन) पहुँचती है, आपके शब्द कभी नहीं।',
    notCounted: 'हम शिकायत आगे नहीं भेजते, और इस शिकायत का कुछ भी नहीं रखा गया।', back: '← बिक्री के बारे में पूछें',
    draftH: 'भेजने को तैयार', draftLead: '[कोष्ठक] वाली जगहें भरें, फिर जनसुनवाई पर या पहले दफ़्तर को चिट्ठी में चिपका दें। यह इसी फ़ोन पर रहता है।',
    letterH: 'प्रार्थना पत्र', scriptH: 'फ़ोन पर क्या कहें', copy: 'कॉपी करें', copied: 'कॉपी हो गया', share: 'भेजें', listen: 'सुनें', stop: 'रोकें',
    madeBy: 'यह आपकी बात, ऊपर के दफ़्तरों और आपकी जाँची पर्ची से कोड ने लिखा है। इसे AI ने नहीं लिखा, और इसमें कुछ भी मनगढ़ंत नहीं।',
  },
}

/** What the ready-made application is built from: the routed reply, the farmer's own words (quoted as said), the
 *  district (said, or picked on the page), the first office's name and a checked slip handed over from /slip. */
export interface DraftIn { r: ComplaintReply; words: string; district: string | null; office: string; slip: ComplaintSlip | null; today: string }

/** A slip check that led to the complaint, as the farmer would put it to an official: the server's figures only, no
 *  assumed rate and no advice (the slip page's own sentences speak to the farmer). */
function fact(c: SlipCheck, lang: UiLang): string {
  const hi = lang === 'hi'
  const r = (n?: number) => rupees(n ?? 0)
  const gap = r(Math.abs(c.diff ?? 0))
  switch (c.key) {
    case 'gross': return hi ? `पर्ची पर तौल × दर = ${r(c.calc)} बनता है, पर कुल ${r(c.printed)} लिखा है।`
      : `On my slip, weight × rate comes to ${r(c.calc)}, but the total says ${r(c.printed)}.`
    case 'net': return hi ? `पर्ची के हिसाब से कुल − कटौती (${r(c.deductions)}) = ${r(c.calc)} बनता है, पर मुझे ${r(c.printed)} दिए गए: ${gap} कम।`
      : `By the slip, total − deductions (${r(c.deductions)}) = ${r(c.calc)}, but I was paid ${r(c.printed)}: ${gap} short.`
    case 'commission': return hi ? `आढ़त बिक्री का ${c.pct}% काटी गई।` : `Commission of ${c.pct}% of the sale was deducted.`
    case 'labour': return hi ? `पल्लेदारी ${r(c.per_qtl)} प्रति क्विंटल काटी गई।` : `Loading labour of ${r(c.per_qtl)} a quintal was deducted.`
    case 'weighing': return hi ? `तौलाई ${r(c.per_qtl)} प्रति क्विंटल काटी गई।` : `Weighing of ${r(c.per_qtl)} a quintal was deducted.`
    default: return ''
  }
}

const qtl = (n: number) => n.toLocaleString('en-IN', { maximumFractionDigits: 2 })

function slipLine(s: ComplaintSlip, lang: UiLang): string | null {
  const f = s.fields
  const hi = lang === 'hi'
  const parts = [
    f.date_text && (hi ? `तारीख़ ${f.date_text}` : `date ${f.date_text}`),
    f.mandi_text && (hi ? `मंडी ${f.mandi_text}` : `mandi ${f.mandi_text}`),
    f.crop_text && (hi ? `फ़सल ${f.crop_text}` : `crop ${f.crop_text}`),
    f.weight_qtl != null && (hi ? `तौल ${qtl(f.weight_qtl)} क्विंटल` : `weight ${qtl(f.weight_qtl)} quintals`),
    f.rate_rs_per_qtl != null && (hi ? `दर ${rupees(f.rate_rs_per_qtl)} प्रति क्विंटल` : `rate ${rupees(f.rate_rs_per_qtl)} a quintal`),
    f.net_rs != null && (hi ? `भुगतान ${rupees(f.net_rs)}` : `amount paid ${rupees(f.net_rs)}`),
  ].filter(Boolean)
  const found = s.failed.map((c) => fact(c, lang)).filter(Boolean)
  const lines = [
    parts.length ? (hi ? `मेरी बिक्री पर्ची के अनुसार: ${parts.join(', ')}।` : `My sale slip shows: ${parts.join(', ')}.`) : '',
    found.join(' '),
  ].filter(Boolean)
  return lines.length ? lines.join('\n') : null
}

// Hindi puts the place first (क्रय केंद्र पर भुगतान नहीं मिला), English after (Payment not received at a purchase centre)
const what = (r: ComplaintReply, lang: UiLang) => (!r.where ? r.label : lang === 'hi' ? `${r.where} ${r.label}` : `${r.label} ${r.where}`)

// the keep-ready list speaks to the farmer ("your registration number"); the farmer's letter says it in the first person
const mine = (keep: string, lang: UiLang) => (lang === 'hi' ? keep.replaceAll('आपका', 'मेरा')
  : keep.replace(/\byour\b/g, 'my').replace(/\byou\b/g, 'I'))

const join = (xs: (string | null | undefined)[]) => xs.filter((x): x is string => x != null).join('\n')

/** The application, as a letter. Nothing is invented: what we don't know stays a [blank] for the farmer to fill. */
export function letter({ r, words, district, office, slip, today }: DraftIn, lang: UiLang): string {
  const w = what(r, lang)
  const sl = slip && slipLine(slip, lang)
  if (lang === 'hi') {
    const dist = district ?? '[ज़िला]'
    return join([
      'सेवा में,', office, '',
      `विषय: ${w}, ज़िला ${dist}`, '',
      'महोदय,',
      `मैं [आपका नाम], गाँव [गाँव का नाम], ज़िला ${dist} का किसान हूँ। मेरी शिकायत: ${w}।`,
      words ? `मेरे शब्दों में: “${words}”` : null,
      sl, r.ask,
      `मेरे पास उपलब्ध: ${mine(r.keep, lang)}।`, '',
      'भवदीय,', '[आपका नाम]', 'मोबाइल: [मोबाइल नंबर]', `तारीख़: ${today}`,
    ])
  }
  const dist = district ?? '[district]'
  return join([
    'To,', office, '',
    `Subject: ${w}, district ${dist}`, '',
    'Sir or Madam,',
    `I am [your name], a farmer from village [village], district ${dist}. My complaint: ${w}.`,
    words ? `In my own words: “${words}”` : null,
    sl, r.ask,
    `Available with me: ${mine(r.keep, lang)}.`, '',
    'Yours faithfully,', '[your name]', 'Mobile: [mobile number]', `Date: ${today}`,
  ])
}

/** Thirty seconds on the phone: who, what, the slip's finding, what is asked, and the complaint number to note down. */
export function script({ r, district, slip }: DraftIn, lang: UiLang): string {
  const w = what(r, lang)
  const found = slip?.failed.map((c) => fact(c, lang)).filter(Boolean).join(' ')
  const xs = lang === 'hi' ? [
    `नमस्ते। मेरा नाम [आपका नाम] है, मैं ${district ? `ज़िला ${district}` : '[ज़िला]'} का किसान हूँ।`,
    `मेरी शिकायत है: ${w}।`, found || null, r.ask,
    'कृपया मेरी शिकायत दर्ज कर लीजिए और शिकायत नंबर बता दीजिए।',
  ] : [
    `Hello. My name is [your name], a farmer from ${district ? `${district} district` : '[district]'}.`,
    `My complaint: ${w}.`, found || null, r.ask,
    'Please register my complaint and tell me the complaint number.',
  ]
  return xs.filter(Boolean).join(' ')
}
