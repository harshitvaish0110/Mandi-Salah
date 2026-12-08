import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { Icon, Loading, Note, Page, Plate, Title } from '../components/ui'
import { copy, NUMBERS, say, TEXTS, type Key } from '../copy/slip'
import { checkSlip, shareSlip, type ComplaintPick, type SlipCheck, type SlipFields, type SlipSale } from '../lib/api'
import { addSale } from '../lib/mine'
import { useUi } from '../lib/i18n'

// a phone photo is 3-8 MB; 1600 px on the long side keeps the print legible at a few hundred KB
async function shrink(file: File): Promise<string> {
  const img = await createImageBitmap(file)
  const k = Math.min(1, 1600 / Math.max(img.width, img.height))
  const canvas = Object.assign(document.createElement('canvas'), { width: Math.round(img.width * k), height: Math.round(img.height * k) })
  canvas.getContext('2d')!.drawImage(img, 0, 0, canvas.width, canvas.height)
  return canvas.toDataURL('image/jpeg', 0.85)
}

export default function Slip() {
  const { lang } = useUi()
  const c = copy[lang]
  const [fields, setFields] = useState<Record<Key, string> | null>(null)
  const [checks, setChecks] = useState<SlipCheck[]>([])
  const [readBy, setReadBy] = useState<string | null>(null)
  const [busy, setBusy] = useState<'' | 'reading' | 'checking'>('')
  const [error, setError] = useState('')
  const [preview, setPreview] = useState('')
  const [complaint, setComplaint] = useState<ComplaintPick | null>(null)
  const [sale, setSale] = useState<SlipSale | null>(null)
  const [kept, setKept] = useState(false)
  const [checked, setChecked] = useState<SlipFields | null>(null)   // the figures the checks shown were worked out from
  const [shared, setShared] = useState<'' | 'busy' | 'yes' | 'off' | string>('')

  const show = (f: SlipFields, list: SlipCheck[], pick: ComplaintPick | null = null, s: SlipSale | null = null) => {
    setComplaint(pick)
    setSale(s)
    setKept(false)
    setChecked(f)
    setShared('')
    setFields(Object.fromEntries([...NUMBERS, ...TEXTS].map((k) => [k, f[k] == null ? '' : String(f[k])])) as Record<Key, string>)
    setChecks(list)
  }
  const blank = () => { setError(''); setReadBy(null); show({}, []) }

  const pick = async (file?: File) => {
    if (!file) return
    setError(''); setBusy('reading'); setChecks([])
    try {
      const image = await shrink(file)
      setPreview(image)
      const r = await checkSlip({ image })
      setReadBy(r.read_by); show(r.fields, r.checks, r.complaint, r.sale)
    } catch {
      setError(c.failed); blank()
    } finally { setBusy('') }
  }

  const recheck = async (e: FormEvent) => {
    e.preventDefault()
    if (!fields) return
    setBusy('checking'); setError('')
    const f: SlipFields = {}
    for (const k of NUMBERS) f[k] = fields[k].trim() === '' ? null : Number(fields[k].replace(/,/g, ''))
    for (const k of TEXTS) f[k] = fields[k].trim() || null
    try { const r = await checkSlip({ fields: f }); show(r.fields, r.checks, r.complaint, r.sale) } catch (x) { setError((x as Error).message) } finally { setBusy('') }
  }

  return (
    <Page busy={!!busy}>
      <Title sub={c.lead}>{c.h1}</Title>

      <section className="panel p-4 sm:p-5">
        <div className="flex flex-wrap items-center gap-3">
          <label className={`btn btn-primary cursor-pointer text-[1.0625rem] has-[input:focus-visible]:outline-2 has-[input:focus-visible]:outline-offset-2 has-[input:focus-visible]:outline-reflect ${busy ? 'pointer-events-none opacity-60' : ''}`}>
            <Icon name="camera" />
            {busy === 'reading' ? c.reading : c.photo}
            <input type="file" accept="image/*" className="sr-only" disabled={!!busy}
                   onChange={(e) => { pick(e.target.files?.[0]); e.target.value = '' }} />
          </label>
          <button type="button" onClick={blank} disabled={!!busy} className="btn btn-line">{c.type}</button>
        </div>
        <p className="cap mt-3">{c.privacy}</p>
        {busy === 'reading' && <div className="mt-3"><Loading>{c.reading}</Loading></div>}
      </section>
      {error && <Note kind="stop" role="alert" className="mt-4">{error}</Note>}

      {fields && (
        <form onSubmit={recheck} aria-labelledby="fig-h" className="mt-6 panel p-4 sm:p-5">
          <div className="flex items-start gap-4">
            <div className="flex-1">
              <h2 id="fig-h" className="h-sec">{c.figures}</h2>
              <p className="cap mt-1">{readBy ? c.readBy(readBy) : c.typed}</p>
            </div>
            {preview && readBy && <img src={preview} alt="" className="h-20 w-auto rounded-[3px] border border-lane" />}
          </div>
          <div className="mt-4 grid grid-cols-2 gap-x-3 gap-y-3 sm:grid-cols-3">
            {[...NUMBERS, ...TEXTS].map((k) => (
              <label key={k} className="block">
                <span className="label">{c.labels[k]}</span>
                <input value={fields[k]} onChange={(e) => setFields({ ...fields, [k]: e.target.value })}
                       className="field font-bold tabular-nums" lang={lang}
                       inputMode={(NUMBERS as readonly string[]).includes(k) ? 'decimal' : 'text'} />
              </label>
            ))}
          </div>
          <button type="submit" disabled={!!busy} className="btn btn-white mt-4">
            {busy === 'checking' ? c.checking : c.again}
          </button>
        </form>
      )}

      {checks.length > 0 && (
        <section aria-labelledby="checks-h" className="mt-6 panel p-4 sm:p-5">
          <h2 id="checks-h" className="h-sec">{c.checks}</h2>
          <ul className="mt-3 flex flex-col gap-2.5">
            {checks.map((x) => (
              <li key={x.key} className={`flex gap-3 rounded-[3px] border-l-4 py-1.5 pl-3 leading-snug ${x.ok === false ? 'border-stop' : x.ok ? 'border-reflect' : 'border-caution'}`}>
                {x.ok === false ? <Icon name="warn" className="mt-0.5 size-[18px] text-stop" />
                  : x.ok ? <Icon name="check" className="mt-0.5 size-[18px] text-reflect" />
                  : <Icon name="info" className="mt-0.5 size-[18px] text-caution" />}
                <span className="sr-only">{x.ok === false ? (lang === 'hi' ? 'ध्यान दें:' : 'Check:') : x.ok ? (lang === 'hi' ? 'ठीक:' : 'OK:') : ''}</span>
                <span lang={lang}>{say(x, lang)}</span>
              </li>
            ))}
          </ul>
          <p className="cap mt-4"><Plate assumed>{lang === 'hi' ? 'अनुमान' : 'assumed'}</Plate> {c.usual}</p>
          {complaint && (
            <Note kind="stop" className="mt-4">
              <p className="font-bold">{c.wrong}</p>
              {/* the checked figures ride along in the browser only, for the ready-made application there */}
              <Link to="/complaint" state={{ pick: complaint, slip: checked && { fields: checked, failed: checks.filter((x) => x.ok === false && complaint.because.includes(x.key)) } }}
                    className="btn btn-white btn-sm mt-2">{c.who}<Icon name="arrow" turn={90} className="size-4" /></Link>
            </Note>
          )}
          {sale?.crop && (
            <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2">
              {kept ? <p role="status" className="font-bold">{c.kept} <Link to="/my" className="link">{c.open}</Link></p>
                : <button type="button" className="btn btn-line"
                          onClick={() => {
                            addSale({ at: sale.date ?? new Date().toLocaleDateString('en-CA'), crop: sale.crop!, qty: sale.qty, rate: sale.rate,
                                      mandi: sale.mandi ?? '', ...(sale.paid ? { paid: sale.paid } : {}) })
                            setKept(true)
                          }}>{c.keep}</button>}
            </div>
          )}
        </section>
      )}

      {checked?.weight_qtl && checked.rate_rs_per_qtl && checks.length > 0 && (
        <section aria-labelledby="share-h" className="mt-6 panel p-4 sm:p-5">
          <h2 id="share-h" className="h-sec">{c.shareH}</h2>
          <p className="cap mt-1 max-w-[70ch]">{c.shareWhat}</p>
          {shared === 'yes' ? <p role="status" className="mt-3 font-bold">{c.shared} <Link to="/dashboard" className="link">{c.dashboard}</Link></p>
            : shared === 'off' ? <p role="status" className="mt-3">{c.sharedOff}</p>
            : (
              <>
                <button type="button" className="btn btn-line mt-3" disabled={shared === 'busy'}
                        onClick={async () => {
                          setShared('busy')
                          try { setShared((await shareSlip(checked)).shared ? 'yes' : 'off') } catch (x) { setShared((x as { status?: number }).status === 422 ? c.shareNoMandi : c.shareFailed) }
                        }}>{shared === 'busy' ? c.sharing : c.share}</button>
                {shared && shared !== 'busy' && <Note kind="stop" role="alert" className="mt-3">{shared}</Note>}
              </>
            )}
        </section>
      )}

      <p className="mt-10 border-t border-lane pt-4">
        <Link to="/ask" className="link">{lang === 'hi' ? '← सलाह पूछें' : '← Ask for advice'}</Link>
      </p>
    </Page>
  )
}
