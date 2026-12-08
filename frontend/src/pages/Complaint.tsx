import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { MicButton } from '../components/FollowUp'
import { Icon, Loading, Milestone, Note, Page, Plate, Sign, Title } from '../components/ui'
import { copy, letter, script, type DraftIn } from '../copy/complaint'
import { sendComplaint, type ComplaintPick, type ComplaintReply, type ComplaintSlip } from '../lib/api'
import { day, useUi, type UiLang } from '../lib/i18n'
import { getMine } from '../lib/mine'
import { useDictation, useSpeaker } from '../lib/speech'

interface District { en: string; hi: string }

// phone lines take a call, not a letter: the application is addressed to the first office after them
const CALL_ONLY = new Set(['fcs', 'nch'])

const host = (url: string) => new URL(url).hostname.replace(/^www\./, '')

export default function Complaint() {
  const { lang } = useUi()
  const c = copy[lang]
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [r, setR] = useState<ComplaintReply | null>(null)
  const [error, setError] = useState('')
  const mic = useDictation(setText)
  // the district for the offices' names and the application: as said, else the one saved in My Mandi; the farmer can change it
  const [dist, setDist] = useState('')
  const [districts, setDistricts] = useState<District[]>([])
  const [slip, setSlip] = useState<ComplaintSlip | null>(null)
  const got = (x: ComplaintReply) => { setR(x); setDist(x.district ?? getMine()?.slots.district ?? '') }

  useEffect(() => {
    const ctl = new AbortController()
    fetch('/api/schemes/districts', { signal: ctl.signal }).then((x) => (x.ok ? x.json() : [])).then(setDistricts).catch(() => {})
    return () => ctl.abort()
  }, [])

  const [sent, setSent] = useState('')
  const send = (q: string) => {
    if (q.trim().length < 3 || busy || (r && q.trim() === sent)) return     // counted once, not per press
    setSent(q.trim())
    setSlip(null)              // typed anew: the slip may be about another sale, so it no longer goes into the application
    setBusy(true)
    setError('')
    sendComplaint(q.trim(), lang).then(got).catch((e: Error) => setError(e.message)).finally(() => setBusy(false))
  }
  const submit = (e: FormEvent) => { e.preventDefault(); send(text) }

  // opened from a failed slip check: the problem was picked by code; asked once, then the page forgets it (a reload
  // must not count it again). The checked figures stay in the browser, for the application below.
  const location = useLocation()
  const navigate = useNavigate()
  const asked = useRef(false)
  useEffect(() => {
    const st = location.state as { pick?: ComplaintPick; slip?: ComplaintSlip | false } | null
    if (!st?.pick || asked.current) return
    asked.current = true
    navigate(location.pathname, { replace: true, state: null })
    setSlip(st.slip || null)
    setBusy(true)
    sendComplaint('', lang, st.pick).then(got).catch((e: Error) => setError(e.message)).finally(() => setBusy(false))
  }, [location, navigate, lang])

  const chosen = districts.find((d) => d.en.toLowerCase() === dist.toLowerCase())
  const named = chosen?.[lang] ?? r?.district_label ?? null
  const nameOf = (x: ComplaintReply['contacts'][number]) => (chosen && x.template ? x.template.replace('{district}', chosen[lang]) : x.name)

  return (
    <Page busy={busy}>
      <Title sub={c.lead}>{c.h1}</Title>

      <section className="panel p-4 sm:p-5">
        <form onSubmit={submit} className="grid gap-3">
          <label className="block">
            <span className="label">{c.label}</span>
            <textarea value={text} onChange={(e) => setText(e.target.value)} lang="hi" maxLength={500} rows={3} placeholder={c.examples[0]}
                      className="field text-[1.0625rem]" />
          </label>
          <div className="flex flex-wrap gap-2">
            <MicButton mic={mic} text={text} label={c.speak} listening={c.listening} />
            <button type="submit" disabled={busy} className="btn btn-primary grow px-5 sm:grow-0">
              {busy ? c.sending : c.send}<Icon name="arrow" turn={90} className="size-4" />
            </button>
          </div>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          {c.examples.map((x) => (
            <button key={x} type="button" onClick={() => { setText(x); send(x) }} disabled={busy} lang="hi"
                    className="btn btn-line btn-sm text-left font-semibold">{x}</button>
          ))}
        </div>
      </section>
      {error && <Note kind="stop" role="alert" className="mt-4">{error}</Note>}

      <div aria-live="polite" className="mt-6">
        {busy && <Loading>{c.sending}</Loading>}
        {!busy && r && <>
          <Sign tone="blue" arrive={r.label} aria-labelledby="cmp-h">
            <h2 id="cmp-h" className="text-[1.375rem] font-extrabold leading-tight">{r.by === 'slip' && <span className="block text-[0.8125rem] font-bold text-facility-ink">{c.fromSlip}</span>}{r.label}</h2>
            {(r.where || named) && <p className="mt-1 text-facility-ink">{[r.where, named].filter(Boolean).join(' · ')}</p>}
            {districts.length > 0 && (
              <label className="mt-3 block max-w-xs">
                <span className="text-[0.8125rem] font-bold text-facility-ink">{c.district}</span>
                <select value={chosen?.en ?? ''} onChange={(e) => setDist(e.target.value)} className="field mt-1">
                  <option value="">{c.pickDistrict}</option>
                  {districts.map((d) => <option key={d.en} value={d.en}>{d[lang]}</option>)}
                </select>
              </label>
            )}
            <h3 className="mt-4 text-[0.8125rem] font-bold text-facility-ink">{c.order}</h3>
            <ol className="mt-2 flex flex-col gap-2">
              {r.contacts.map((x, i) => (
                <li key={x.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[6px] bg-[rgb(0_0_0/0.18)] p-2.5">
                  <Milestone n={i + 1} lit={i === 0} />
                  <span className="sr-only">{i + 1}.</span>
                  <span className="min-w-0 flex-1 basis-48">
                    <b className="font-bold">{nameOf(x)}</b>
                    <span className="mt-1 flex flex-wrap gap-1.5">
                      <Plate>{c.source}: {x.source_url
                        ? <a href={x.source_url} target="_blank" rel="noreferrer" title={x.source}>{host(x.source_url)}</a>
                        : x.source} · {day(x.date, lang, true)}</Plate>
                      {x.hours && <Plate>{c.hours}: {x.hours}</Plate>}
                      {x.assumption && <Plate assumed>{c.assumed}</Plate>}
                    </span>
                  </span>
                  <span className="flex min-w-0 flex-wrap gap-2">
                    {x.phone && <a href={`tel:${x.phone.replaceAll('-', '')}`} className="btn btn-white"><Icon name="phone" className="size-4" />{c.call} {x.phone}</a>}
                    {x.id === 'cm' && x.url && <a href={x.url} target="_blank" rel="noreferrer" className="btn btn-line">{c.open} Jansunwai<Icon name="out" className="size-4" /></a>}
                  </span>
                </li>
              ))}
            </ol>
            {r.note && (
              <div className="mt-4 rounded-[6px] bg-[rgb(0_0_0/0.18)] p-2.5">
                <h3 className="text-[0.8125rem] font-bold text-facility-ink">{c.rule}</h3>
                <p className="mt-1">{r.note.text}</p>
                <span className="mt-1.5 flex flex-wrap items-center gap-2">
                  <Plate>{c.source}: {r.note.source_url
                    ? <a href={r.note.source_url} target="_blank" rel="noreferrer" title={r.note.source}>{host(r.note.source_url)}</a>
                    : r.note.source}</Plate>
                  {r.note.link && <a href={r.note.link} target="_blank" rel="noreferrer" className="btn btn-line btn-sm">{r.note.link_label}<Icon name="out" className="size-4" /></a>}
                </span>
              </div>
            )}
            <p className="mt-4"><b>{c.keep}:</b> {r.keep}</p>
            <p className="mt-3 text-[0.8125rem] text-facility-ink">{c.by(r.by)}</p>
          </Sign>
          <p className="cap mt-3">{r.counted ? c.counted : c.notCounted}</p>
          {(() => {
            const to = r.contacts.find((x) => !CALL_ONLY.has(x.id)) ?? r.contacts[0]
            const inp: DraftIn = { r, words: sent, district: named, office: to ? nameOf(to) : '', slip,
                                   today: day(new Date().toLocaleDateString('en-CA'), lang, true) }
            const l = letter(inp, lang), s = script(inp, lang)
            return <Draft key={l + s} letter={l} script={s} lang={lang} />   // a new reply or district starts a fresh draft
          })()}
        </>}
      </div>
      <p className="mt-10 border-t border-lane pt-4"><Link to="/ask" className="link">{c.back}</Link></p>
    </Page>
  )
}

/** The application and the call script, editable here; copied, read aloud or shared from this phone, never sent by us. */
function Draft({ letter, script, lang }: { letter: string; script: string; lang: UiLang }) {
  const c = copy[lang]
  const [which, setWhich] = useState<'letter' | 'script'>('letter')
  const [texts, setTexts] = useState({ letter, script })
  const [copied, setCopied] = useState(false)
  const speaker = useSpeaker(lang)
  const value = texts[which]
  const copyIt = () => navigator.clipboard?.writeText(value).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000) })
  const share = () => (typeof navigator.share === 'function'
    ? navigator.share({ text: value }).catch(() => {})                       // closing the share sheet is not an error
    : window.open(`https://wa.me/?text=${encodeURIComponent(value)}`, '_blank', 'noreferrer'))

  return (
    <section className="panel mt-6 p-4 sm:p-5" aria-labelledby="draft-h">
      <h2 id="draft-h" className="text-[1.25rem] font-extrabold leading-tight">{c.draftH}</h2>
      <p className="mt-1 text-muted">{c.draftLead}</p>
      <div className="mt-3 flex flex-wrap gap-2" role="group">
        {(['letter', 'script'] as const).map((k) => (
          <button key={k} type="button" aria-pressed={which === k} onClick={() => { setWhich(k); setCopied(false) }}
                  className={`btn btn-sm ${which === k ? 'btn-white' : 'btn-line'}`}>{k === 'letter' ? c.letterH : c.scriptH}</button>
        ))}
      </div>
      <label className="mt-3 block">
        <span className="sr-only">{which === 'letter' ? c.letterH : c.scriptH}</span>
        <textarea value={value} onChange={(e) => setTexts({ ...texts, [which]: e.target.value })} lang={lang}
                  rows={which === 'letter' ? 16 : 9} className="field bg-asphalt text-[1rem] leading-relaxed" />
      </label>
      <div className="mt-3 flex flex-wrap gap-2">
        {navigator.clipboard && <button type="button" onClick={copyIt} className="btn btn-primary px-5">
          {copied && <Icon name="check" className="size-4" />}{copied ? c.copied : c.copy}</button>}
        <button type="button" onClick={share} className="btn btn-line">{c.share}<Icon name="out" className="size-4" /></button>
        {speaker.available && <button type="button" onClick={() => speaker.toggle(value.replace(/\[[^\]]*\]/g, ''))} className="btn btn-line">
          <Icon name={speaker.speaking ? 'stop' : 'speaker'} className="size-4" />{speaker.speaking ? c.stop : c.listen}</button>}
      </div>
      <p role="status" className="sr-only">{copied ? c.copied : ''}</p>
      <p className="cap mt-3">{c.madeBy}</p>
    </section>
  )
}
