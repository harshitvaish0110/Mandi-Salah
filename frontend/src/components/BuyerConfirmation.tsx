import { useEffect, useState, type FormEvent } from 'react'
import { agreementAmountsPaise, agreementCostsPaise, agreementPaise, buyerKey, buyerTotals, readConfirmations, saveConfirmations, type BuyerAgreement } from '../lib/buyerConfirmation'
import type { Option } from '../lib/api'
import { cropName, quintals, rupeesAndPaise, useUi } from '../lib/i18n'
import RemainingMandiComparison from './RemainingMandiComparison'

const blank = { id: null as number | null, name: '', quantity: '', price: '', transport: '', otherCosts: '' }

export default function BuyerConfirmation({ planId, crop, load, options, namesHi }: {
  planId: string; crop: string; load: number; options?: Option[]; namesHi: Record<string, string>
}) {
  const { lang } = useUi()
  const l = (en: string, hi: string) => lang === 'hi' ? hi : en
  const unit = l('qtl', 'क्विंटल')
  const buyerName = (b: BuyerAgreement) => b.name || l(`Buyer ${b.id}`, `खरीदार ${b.id}`)
  const [buyers, setBuyers] = useState(() => readConfirmations(planId, load))
  const [draft, setDraft] = useState<typeof blank | null>(() => buyers.length ? null : blank)
  const [notice, setNotice] = useState<'storage' | 'changed' | null>(null)
  const [saving, setSaving] = useState(false)
  const totals = buyerTotals(load, buyers)!
  const otherBuyers = draft?.id == null ? buyers : buyers.filter(b => b.id !== draft.id)
  const available = draft?.id == null ? totals.remaining : buyerTotals(load, otherBuyers)!.remaining
  const entry = draft && { id: draft.id ?? (buyers.at(-1)?.id ?? 0) + 1, name: draft.name.trim(),
    quantity: Number(draft.quantity), price: Number(draft.price),
    transport: Number(draft.transport), otherCosts: Number(draft.otherCosts) }
  const proposed = entry ? (draft?.id == null ? [...buyers, entry] : buyers.map(b => b.id === entry.id ? entry : b)) : null
  const preview = proposed && buyerTotals(load, proposed)

  useEffect(() => {
    function refresh(event: StorageEvent) {
      if (event.key !== buyerKey(planId) && event.key !== null) return
      const latest = readConfirmations(planId, load)
      setBuyers(latest)
      setDraft(latest.length ? null : blank)
      setNotice('changed')
    }
    window.addEventListener('storage', refresh)
    return () => window.removeEventListener('storage', refresh)
  }, [planId, load])

  async function record(next: BuyerAgreement[]) {
    setSaving(true)
    try {
      const result = await saveConfirmations(planId, load, buyers, next)
      setBuyers(result.buyers)
      setDraft(result.buyers.length ? null : blank)
      setNotice(result.changed ? 'changed' : null)
    } catch {
      setNotice('storage')
    } finally {
      setSaving(false)
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault()
    if (proposed && preview && !saving) void record(proposed)
  }

  return <section id="buyer-confirmation" aria-labelledby="buyer-confirmation-title" tabIndex={-1}
    className="scroll-mt-20 px-4 py-4 sm:px-5">
    <h2 className="h-sec" id="buyer-confirmation-title">{l('Buyer confirmations', 'खरीदारों की पुष्टि')}</h2>
    <p>{cropName(crop, lang)} · {l('Total load', 'कुल माल')} {quintals(load)} {unit}</p>
    <div className="my-3 grid gap-2 border-y border-lane py-3 sm:grid-cols-2" aria-live="polite" aria-atomic="true">
      <p>{l('Total confirmed value before costs', 'ख़र्च से पहले कुल तय रकम')}<strong className="block">{rupeesAndPaise(totals.gross)}</strong></p>
      <p>{l('Your costs for confirmed sales', 'तय सौदों पर आपका कुल ख़र्च')}<strong className="block">{rupeesAndPaise(totals.costs)}</strong></p>
      <p>{l('Take-home from confirmed buyers', 'तय सौदों से ख़र्च काटकर कमाई')}<strong className="block">{rupeesAndPaise(totals.net)}</strong></p>
      <p>{l('Left to sell', 'बेचने के लिए बाकी')}<strong className="block">{quintals(totals.remaining)} {unit}</strong></p>
    </div>
    <RemainingMandiComparison planId={planId} load={load} quantity={totals.remaining} confirmedNet={totals.net}
      hasBuyers={buyers.length > 0} originalOptions={options} namesHi={namesHi} />
    {buyers.length > 0 && <ul className="divide-y divide-lane">
      {buyers.map(b => {
        const amounts = agreementAmountsPaise(b)!
        return <li key={b.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
          <div className="min-w-0">
            <strong className="break-words">{buyerName(b)}</strong>
            <p>{quintals(b.quantity)} {unit} × {rupeesAndPaise(b.price)}/{unit} = {rupeesAndPaise(amounts.gross / 100)}</p>
            <p className="text-sm">{l('Transport', 'भाड़ा')} {rupeesAndPaise(b.transport)} · {l('Other costs', 'अन्य ख़र्च')} {rupeesAndPaise(b.otherCosts)}</p>
            <p className="font-bold">{l('Take-home', 'ख़र्च काटकर कमाई')} {rupeesAndPaise(amounts.net / 100)}</p>
          </div>
          {!draft && <div className="flex flex-wrap gap-2">
            <button type="button" className="btn btn-line" disabled={saving} aria-label={l(`Edit ${buyerName(b)}`, `${buyerName(b)} की पुष्टि बदलें`)} onClick={() => {
              setDraft({ id: b.id, name: b.name, quantity: String(b.quantity), price: String(b.price),
                transport: String(b.transport), otherCosts: String(b.otherCosts) })
              setNotice(null)
            }}>{l('Edit', 'बदलें')}</button>
            <button type="button" className="btn btn-line" disabled={saving} aria-label={l(`Remove ${buyerName(b)}`, `${buyerName(b)} की पुष्टि हटाएँ`)}
              onClick={() => void record(buyers.filter(row => row.id !== b.id))}>{l('Remove', 'हटाएँ')}</button>
          </div>}
        </li>
      })}
    </ul>}
    {!draft && totals.remaining > 0 && <button type="button" className="btn btn-primary mt-3" disabled={saving}
      onClick={() => { setDraft(blank); setNotice(null) }}>{l('Add another buyer', 'एक और खरीदार जोड़ें')}</button>}
    {draft && entry && <form onSubmit={submit} className="mt-3">
      <fieldset disabled={saving}>
        <legend className="font-bold">{draft.id == null ? l('Add a buyer', 'खरीदार जोड़ें') : l('Edit buyer agreement', 'खरीदार से तय सौदा बदलें')}</legend>
        <div className="mt-2 grid gap-3 sm:grid-cols-2">
          <label className="grid gap-1 text-sm font-bold sm:col-span-2">{l('Buyer name (optional)', 'खरीदार का नाम (वैकल्पिक)')}
            <input className="field" type="text" value={draft.name} onChange={e => setDraft({ ...draft, name: e.target.value })} /></label>
          <label className="grid gap-1 text-sm font-bold">{l('Agreed quantity (qtl)', 'तय मात्रा (क्विंटल)')}
            <input className="field" type="number" inputMode="decimal" required min="0" max={available} step="any"
              value={draft.quantity} onChange={e => setDraft({ ...draft, quantity: e.target.value })} /></label>
          <label className="grid gap-1 text-sm font-bold">{l('Agreed price (₹/qtl)', 'तय भाव (₹/क्विंटल)')}
            <input className="field" type="number" inputMode="decimal" required min="0.01" step="0.01"
              value={draft.price} onChange={e => setDraft({ ...draft, price: e.target.value })} /></label>
        </div>
        <fieldset className="mt-3">
          <legend className="font-bold">{l('Your costs for this buyer', 'इस सौदे पर आपका ख़र्च')}</legend>
          <p className="text-sm">{l('Enter the total you pay for this sale. Leave blank for ₹0.', 'इस सौदे पर आप जितना ख़र्च करेंगे, वह कुल रकम भरें। खाली छोड़ने पर ₹0 माना जाएगा।')}</p>
          <div className="mt-2 grid gap-3 sm:grid-cols-2">
            <label className="grid gap-1 text-sm font-bold">{l('Transport (₹)', 'भाड़ा (₹)')}
              <input className="field" type="number" inputMode="decimal" min="0" step="0.01" placeholder="0"
                value={draft.transport} onChange={e => setDraft({ ...draft, transport: e.target.value })} /></label>
            <label className="grid gap-1 text-sm font-bold">{l('Other costs (₹)', 'अन्य ख़र्च (₹)')}
              <input className="field" type="number" inputMode="decimal" min="0" step="0.01" placeholder="0"
                value={draft.otherCosts} onChange={e => setDraft({ ...draft, otherCosts: e.target.value })} /></label>
          </div>
        </fieldset>
        {draft.quantity && (entry.quantity <= 0 || entry.quantity > available) && <p role="status" className="mt-2 text-caution">
          {l(`Enter more than 0 and up to ${quintals(available)} qtl for this buyer.`, `इस खरीदार की मात्रा 0 से अधिक और ${quintals(available)} क्विंटल तक भरें।`)}</p>}
        {draft.price && draft.quantity && entry.quantity > 0 && entry.quantity <= available && agreementPaise(entry) === null && <p role="status" className="mt-2 text-caution">
          {l('Check the price per quintal. Use rupees and up to two decimal places.', 'प्रति क्विंटल भाव जाँचें। रुपये में दशमलव के बाद दो अंक तक भरें।')}</p>}
        {agreementCostsPaise(entry) === null && <p role="status" className="mt-2 text-caution">
          {l('Enter costs of ₹0 or more, with up to two decimal places.', 'ख़र्च ₹0 या अधिक भरें। दशमलव के बाद दो अंक तक भरें।')}</p>}
        {preview && <p className="mt-2" role="status">{l(
          `After saving, you’ll take home ${rupeesAndPaise(preview.net)} from confirmed buyers, with ${quintals(preview.remaining)} qtl left to sell.`,
          `सहेजने पर तय सौदों से ख़र्च काटकर ${rupeesAndPaise(preview.net)} मिलेंगे और ${quintals(preview.remaining)} क्विंटल बेचने के लिए बचेगा।`)}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="submit" className="btn btn-primary" disabled={!preview}>{l('Save confirmation', 'पुष्टि सहेजें')}</button>
          {buyers.length > 0 && <button type="button" className="btn btn-line" onClick={() => { setDraft(null); setNotice(null) }}>
            {l('Cancel', 'रद्द करें')}</button>}
        </div>
      </fieldset>
    </form>}
    <p className="cap mt-2">{l('Buyer agreements stay on this device with this selling plan.', 'खरीदारों से तय सौदे इसी डिवाइस पर इस बिक्री योजना के साथ रहते हैं।')}</p>
    {notice === 'changed' && <p role="status">{l('The buyers were updated in another tab. Review the latest list.', 'दूसरे टैब में खरीदारों की सूची बदली गई है। नई सूची देखें।')}</p>}
    {notice === 'storage' && <p role="alert">{l('This browser could not save your change.', 'इस ब्राउज़र में आपका बदलाव सहेजा नहीं जा सका।')}</p>}
  </section>
}
