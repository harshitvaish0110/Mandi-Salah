// MSP and government buying for the farmer's district today, on a facility-sign blue panel: the MSP, whether and how the
// government buys the crop, the purchase centre against the mandi after transport (while buying is open), and how to
// sell there. Government information always wears this blue.
import type { ReactNode } from 'react'
import type { Facts } from '../lib/api'
import { cropName, day, mandiName, num, quintals, rupees, type UiLang } from '../lib/i18n'
import DetailSection from './DetailSection'
import { Icon, Plate, Sign, directionsUrl } from './ui'

const b = (x: ReactNode) => <b className="font-bold">{x}</b>
const link = (url: string, label: string) => <a href={url} target="_blank" rel="noreferrer" className="link">{label}</a>
const est = (hi: boolean) => <Plate assumed>{hi ? 'अनुमानित' : 'estimated'}</Plate>

function ProcurementDetails({ title, children }: { title: string; children: ReactNode }) {
  return (
    <DetailSection id="msp-h" title={title}>
      <Sign tone="blue" aria-labelledby="msp-h">{children}</Sign>
    </DetailSection>
  )
}

export default function MspSign({ f, lang, namesHi }: { f: Facts; lang: UiLang; namesHi: Record<string, string> }) {
  const s = f.msp
  const hi = lang === 'hi'
  const crop = cropName(f.crop, lang)
  const schemes = Object.values(s?.scheme_info ?? {})

  if (s?.known && !s.has_msp && schemes.length) {
    return (
      <ProcurementDetails title={hi ? 'MSP और सरकारी मदद' : 'MSP and government help'}>
        <p className="mt-1.5">{hi ? `${crop} पर MSP नहीं है।` : `${crop} has no MSP.`}</p>
        {schemes.map((x) => (
          <div key={x.name.en} className="mt-3 border-t border-reflect/25 pt-2.5">
            <h3 className="font-extrabold">{hi ? x.name.hi : x.name.en}</h3>
            <p className="mt-1 text-[0.9375rem] leading-relaxed">{hi ? x.reported.hi : x.reported.en}</p>
            <p className="mt-1 text-[0.9375rem]">{hi ? <>पात्रता और आवेदन: {x.office.hi}।</> : <>Who qualifies and how to apply: {x.office.en}.</>}</p>
            <p className="mt-2 flex flex-wrap gap-1.5">
              <Plate>{hi ? 'स्रोत' : 'Source'}: <a href={x.source_url} target="_blank" rel="noreferrer">{x.source}</a></Plate>
              {x.verify && <Plate assumed>{hi ? 'ख़बरों से; सरकारी आदेश अभी नहीं देखा' : 'from news reports; the government order not yet seen'}</Plate>}
            </p>
          </div>
        ))}
      </ProcurementDetails>
    )
  }
  if (!s?.known || !s.has_msp || !s.msp_rs_per_qtl) return null
  const c = f.msp_centre
  const m = (x: string) => mandiName(x, lang, namesHi)
  const w = s.window

  const status = (() => {
    if (s.buying === 'centres') {
      if (s.status === 'open' && w?.end) return hi ? <>आपके ज़िले में सरकारी ख़रीद {b(`${day(w.end, lang, true)} तक चालू`)}{w.region && ` (${w.region})`}।</>
        : <>Government buying is {b(`open in your district until ${day(w.end, lang, true)}`)}{w.region && ` (${w.region})`}.</>
      if (s.status === 'upcoming' && w?.start) return hi ? <>सरकारी ख़रीद {b(`${day(w.start, lang, true)} से`)} शुरू होगी।</>
        : <>Government buying {b(`starts on ${day(w.start, lang, true)}`)}.</>
      if (s.status === 'over') return hi ? <>इस मौसम की सरकारी ख़रीद बंद हो चुकी है।</> : <>This season's government buying has closed.</>
      if (s.status === 'by_district') return hi ? <>सरकारी ख़रीद की तारीख़ें {b('ज़िले के हिसाब से')} अलग हैं; अपना गाँव या ज़िला बताकर दोबारा पूछें।</>
        : <>Government buying dates {b('differ by district')}; ask again with your village or district.</>
      if (s.status === 'not_here') return hi ? <>इस मौसम की सरकारी ख़रीद {b('चुने हुए ज़िलों में ही')} है, और आपका ज़िला उनमें नहीं है।</>
        : <>This season the government buys it {b('only in listed districts')}, and yours is not one of them.</>
      return s.usual ? (hi ? <>{s.season} की ख़रीद की तारीख़ें अभी घोषित नहीं हुईं; आम तौर पर {b(s.usual.hi)}।</>
        : <>Purchase dates for {s.season} aren't announced yet; usually {b(s.usual.en)}.</>)
        : (hi ? <>सरकारी ख़रीद की तारीख़ें हमारे पास नहीं हैं।</> : <>We don't have the government's purchase dates.</>)
    }
    if (s.buying === 'none') return hi ? <>पर UP में इसकी सरकारी ख़रीद की कोई व्यवस्था हमें नहीं मिली।</>
      : <>But we found no government buying of it in UP.</>
    if (s.buying === 'cci') return hi ? <>भाव MSP तक गिरे तो भारतीय कपास निगम (CCI) MSP पर ख़रीदता है।</>
      : <>The Cotton Corporation of India buys at MSP when prices fall to it.</>
    const pss = hi ? <>सरकार यह फ़सल PM-AASHA योजना में NAFED या NCCF से तभी ख़रीदती है जब राज्य माँगे, आम तौर पर जब भाव MSP से नीचे हों।</>
      : <>The government buys this crop under PM-AASHA (through NAFED or NCCF) only when the state asks, usually when prices fall below MSP.</>
    return s.usual ? <>{pss}{' '}{hi ? <>पिछले मौसम में UP में ख़रीद {b(s.usual.hi)} हुई, सिर्फ़ फ़ार्मर रजिस्ट्री वाले किसानों से; इस बार की तारीख़ें अभी घोषित नहीं हुईं।</>
      : <>Last season UP bought it {b(s.usual.en)}, only from farmers in the Farmer Registry; this year's dates aren't announced yet.</>}</> : pss
  })()

  return (
    <ProcurementDetails title={hi ? 'MSP और सरकारी ख़रीद' : 'MSP and government buying'}>
      {s.season && <p className="text-sm font-semibold text-facility-ink">{s.season}</p>}
      <p className="mt-2 text-[2rem] font-extrabold leading-none tracking-[-0.01em]">{rupees(s.msp_rs_per_qtl)} <span className="text-base font-bold text-facility-ink">{hi ? 'प्रति क्विंटल' : 'a quintal'}</span></p>
      <p className="mt-2 leading-relaxed">{hi ? <>{crop} का MSP।</> : <>The MSP for {crop.toLowerCase()}.</>}{' '}{status}</p>

      {c && (
        <table className="mt-3 w-full border-collapse text-[0.9375rem]">
          <caption className="sr-only">{hi ? 'सरकारी केंद्र बनाम मंडी, प्रति क्विंटल' : 'Government centre against the mandi, per quintal'}</caption>
          <thead className="sr-only"><tr><th scope="col">{hi ? 'कहाँ' : 'Where'}</th><th scope="col">{hi ? 'हाथ में, प्रति क्विंटल' : 'Kept a quintal'}</th></tr></thead>
          <tbody>
            <tr className="border-y border-reflect/25">
              <th scope="row" className="py-2 pr-2 text-left font-normal">
                <span className="font-bold">{c.centre ? <>{hi ? 'नज़दीकी क्रय केंद्र: ' : 'Nearest purchase centre: '}<span lang="hi">{c.centre.name}</span></> : (hi ? 'सरकारी क्रय केंद्र' : 'Government purchase centre')}</span>
                {c.centre && <span className="block text-[0.8125rem] text-facility-ink" lang="hi">{[c.centre.place, c.centre.block, c.centre.agency].filter(Boolean).join(' · ')}</span>}
                <span className="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-[0.8125rem] text-facility-ink">
                  MSP {rupees(c.msp)}{c.allowance ? ` + ${rupees(c.allowance)}` : ''} − {hi ? 'भाड़ा' : 'transport'} {rupees(c.transport_per_qtl)}
                  {' '}(~{num(c.km)} km{c.centre ? (hi ? ', सीधी दूरी से' : ', from the straight line') : (hi ? ' नज़दीकी मंडी तक' : ' to the nearest mandi')}) {est(hi)}
                </span>
              </th>
              <td className="py-2 text-right text-[1.25rem] font-extrabold">{rupees(c.net_per_qtl)}</td>
            </tr>
            <tr className="border-b border-reflect/25">
              <th scope="row" className="py-2 pr-2 text-left font-normal">
                <span className="font-bold">{hi ? `${m(c.mandi)} मंडी` : `${m(c.mandi)} mandi`}</span>
                <span className="block text-[0.8125rem] text-facility-ink">{hi ? 'भाव' : 'price'} {rupees(c.mandi_price)}, {hi ? 'भाड़ा और मंडी ख़र्च काटकर' : 'after transport and charges'}</span>
              </th>
              <td className="py-2 text-right text-[1.25rem] font-extrabold">{rupees(c.mandi_net_per_qtl)}</td>
            </tr>
          </tbody>
        </table>
      )}
      {c && (
        <p className="mt-2">
          {c.gain_per_qtl > 0
            ? (hi ? <>केंद्र पर {b(`${rupees(c.gain_per_qtl)} प्रति क्विंटल ज़्यादा`)}: आपके {quintals(f.qty_qtl ?? 0)} क्विंटल पर लगभग {b(rupees(c.gain_total))}।</>
              : <>The centre pays {b(`${rupees(c.gain_per_qtl)} more a quintal`)}: about {b(rupees(c.gain_total))} on your {quintals(f.qty_qtl ?? 0)} quintals.</>)
            : (hi ? <>मंडी में {b(`${rupees(-c.gain_per_qtl)} प्रति क्विंटल ज़्यादा`)} मिल रहा है, इसलिए अभी मंडी बेहतर है।</>
              : <>The mandi pays {b(`${rupees(-c.gain_per_qtl)} more a quintal`)}, so the mandi is better right now.</>)}
        </p>
      )}
      {!c && f.centre_near && f.origin && (
        <p className="mt-2 flex flex-wrap items-center gap-x-1.5 gap-y-1">
          {hi ? 'नज़दीकी क्रय केंद्र: ' : 'Nearest purchase centre: '}<b className="font-bold" lang="hi">{f.centre_near.name}</b>
          <span lang="hi">, {f.centre_near.place || f.centre_near.block}</span>, ~{num(f.centre_near.km)} km {est(hi)}
          {' · '}{link(directionsUrl(f.origin, f.centre_near), hi ? 'रास्ता देखें' : 'directions')}
        </p>
      )}
      {!c && f.msp_gap ? (
        <p className="mt-2">{hi ? <>आस-पास मंडी का भाव MSP से {b(`${rupees(f.msp_gap)} प्रति क्विंटल कम`)} है।</>
          : <>The mandi price near you is {b(`${rupees(f.msp_gap)} a quintal below MSP`)}.</>}</p>
      ) : null}

      {s.buying === 'centres' && s.centres && (s.status === 'open' || f.action === 'sell_msp') && (
        <div className="mt-3 border-t border-reflect/25 pt-2.5">
          <h3 className="font-extrabold">{hi ? 'सरकारी केंद्र पर कैसे बेचें' : 'How to sell at a government centre'}</h3>
          <ol className="mt-1.5 flex list-decimal flex-col gap-1.5 pl-5 text-[0.9375rem] leading-relaxed marker:font-bold">
            {s.centres.farmer_id && <li>{hi ? `${s.centres.farmer_id.hi}।` : `${s.centres.farmer_id.en}.`}</li>}
            <li>{hi ? <>फ़ार्मर आईडी नहीं है तो {link(s.centres.register_url ?? s.centres.portal_url, s.centres.portal)} पर पंजीकरण कराएँ{s.centres.needs && <>: {s.centres.needs.hi}</>}।</>
              : <>No Farmer ID? Register on {link(s.centres.register_url ?? s.centres.portal_url, s.centres.portal)}{s.centres.needs && <>: {s.centres.needs.en}</>}.</>}</li>
            {s.quality?.moisture_max_pct && (
              <li>{hi ? <>{crop} सूखा और साफ़ लाएँ: नमी {b(`${s.quality.moisture_max_pct}% तक`)}{s.quality.more && <>, {s.quality.more.hi}</>}।</>
                : <>Bring it dry and clean: moisture {b(`up to ${s.quality.moisture_max_pct}%`)}{s.quality.more && <>, {s.quality.more.en}</>}.</>}</li>
            )}
            <li>{hi ? <>भुगतान {b(`${s.centres.payment_hours} घंटे में`)} आधार से जुड़े बैंक खाते में{s.allowance_rs_per_qtl ? <>; उतराई-सफ़ाई के {b(`${rupees(s.allowance_rs_per_qtl)} प्रति क्विंटल`)} अलग से</> : null}।</>
              : <>Payment {b(`within ${s.centres.payment_hours} hours`)} to your Aadhaar-linked bank account{s.allowance_rs_per_qtl ? <>, plus {b(`${rupees(s.allowance_rs_per_qtl)} a quintal`)} for unloading and cleaning</> : null}.</>}</li>
            {s.centres.finder_url && <li>{hi ? <>{c?.centre || f.centre_near ? 'और केंद्र' : 'नज़दीकी क्रय केंद्र'}: {link(s.centres.finder_url, 'केंद्रों की सूची')}।</>
              : <>{c?.centre || f.centre_near ? 'Other centres' : 'Nearest purchase centre'}: {link(s.centres.finder_url, 'the list of centres')}.</>}</li>}
          </ol>
          <a href={`tel:${s.centres.helpline.replace(/\D/g, '')}`} className="btn btn-white mt-3">
            <Icon name="phone" className="size-[18px]" />{hi ? 'टोल-फ़्री हेल्पलाइन' : 'Toll-free helpline'} {s.centres.helpline}
          </a>
        </div>
      )}
      {s.pulses_full && s.pss && (
        <p className="mt-3 text-[0.9375rem]">{hi ? <>अरहर, उड़द और मसूर: पंजीकृत किसानों से NAFED और NCCF पूरी उपज MSP पर ख़रीदते हैं। पंजीकरण: {link(s.pss.portal_url, s.pss.portal)}।</>
          : <>Tur, urad and masur: NAFED and NCCF buy all of a registered farmer's crop at MSP. Register on {link(s.pss.portal_url, s.pss.portal)}.</>}</p>
      )}
      <p className="mt-3 flex flex-wrap gap-1.5">
        <Plate>{hi ? 'स्रोत' : 'Source'}: <a href={s.source_url ?? '#'} target="_blank" rel="noreferrer">MSP</a></Plate>
        {w?.source_url && <Plate><a href={w.source_url} target="_blank" rel="noreferrer">{hi ? 'ख़रीद की तारीख़ें' : 'purchase dates'}</a></Plate>}
        {s.centres?.source_url && s.buying === 'centres' && <Plate><a href={s.centres.source_url} target="_blank" rel="noreferrer">{hi ? 'पंजीकरण और भुगतान' : 'registration and payment'}</a></Plate>}
        {s.verify && <Plate assumed>{hi ? 'एक और आधिकारिक स्रोत से जाँच बाकी' : 'awaiting a second official source'}</Plate>}
      </p>
    </ProcurementDetails>
  )
}
