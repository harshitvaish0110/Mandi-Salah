// The signature move: the take-home ranking as an overhead gantry direction sign. Each line reads
// "→ Lucknow · 51 km · ₹715 a quintal kept"; the advised line sits on the yellow lane; ranks sit on milestone tablets.
// A new load or vehicle reranks the same lines in place (GSAP Flip; row identity is the mandi), and the lit lane
// slides to the advised line. Line form carries state: a measured road distance is a solid lane line, an estimate a
// dashed one, and a price more than 3 days old wears a plate with a broken edge.
import { useLayoutEffect, useRef } from 'react'
import type { Option } from '../lib/api'
import { day, mandiName, num, quintals, rupees, useUi, vehicleName } from '../lib/i18n'
import { motionNow, reducedMotion } from '../lib/motion'
import { Icon, Milestone, Sign, bearing, compass } from './ui'
import ArrivalComparison from './ArrivalComparison'

type FlipState = ReturnType<NonNullable<ReturnType<typeof motionNow>>['Flip']['getState']>
const STALE_DAYS = 3
const ageDays = (date: string, today: string) => Math.round((Date.parse(today) - Date.parse(date)) / 86_400_000)

export default function Gantry({ options, pick, origin, namesHi, today, qty, footer, planLink }: {
  options: Option[]; pick: string; origin?: { lat: number; lon: number } | null; namesHi: Record<string, string>
  today: string; qty?: number; footer?: React.ReactNode; planLink?: boolean
}) {
  const { lang, t } = useUi()
  const box = useRef<HTMLDivElement>(null)
  const lane = useRef<HTMLDivElement>(null)
  const flip = useRef<FlipState | null>(null)
  const order = `${options.map((o) => `${o.market}:${Math.round(o.net_per_qtl)}`).join('|')}#${pick}`
  const last = useRef(order)
  // the rows' old places are read before React commits the new order (a read only; nothing is written here)
  if (last.current !== order) {
    const m = motionNow()
    if (m && box.current) flip.current = m.Flip.getState(box.current.querySelectorAll('[data-flip-id]'))
    last.current = order
  }

  // the lit lane sits under the advised line: placed after every commit, and again when the rows change height
  // (the webfonts arriving, a narrower window)
  const place = () => {
    const wrap = box.current, ln = lane.current
    if (!wrap || !ln) return
    const row = wrap.querySelector<HTMLElement>('tr[data-lit="true"]')
    ln.hidden = !row
    if (!row) return
    ln.style.top = `${row.getBoundingClientRect().top - wrap.getBoundingClientRect().top}px`
    ln.style.height = `${row.offsetHeight}px`
  }
  useLayoutEffect(() => {
    const wrap = box.current
    if (!wrap) return
    const ro = new ResizeObserver(() => { if (!motionNow()?.gsap.isTweening(lane.current)) place() })
    ro.observe(wrap.querySelector('tbody') ?? wrap)
    return () => ro.disconnect()
  }, [])
  useLayoutEffect(() => {
    place()
    const m = motionNow(), state = flip.current, wrap = box.current
    flip.current = null
    if (!m || !state || !wrap || reducedMotion()) return
    const tl = m.Flip.from(state, {
      targets: wrap.querySelectorAll('[data-flip-id]'), duration: 0.8, ease: 'power3.inOut', simple: true,
      onEnter: (els) => m.gsap.fromTo(els, { opacity: 0 }, { opacity: 1, duration: 0.45, delay: 0.3 }),
    })
    return () => { tl.kill() }
  }, [order])

  return (
    <Sign aria-labelledby="gantry-h" className="!px-0 !pb-3 !pt-4">
      <div className="px-5 pb-3">
        <h2 id="gantry-h" className="h-sec">{t.gantry}</h2>
        {qty ? <p className="mt-0.5 text-sm text-sign-ink">{t.gantrySub(quintals(qty))}</p> : null}
      </div>
      <div ref={box} className="relative px-3">
        <div ref={lane} data-flip-id="lane" hidden aria-hidden="true"
             className="pointer-events-none absolute inset-x-3 rounded-md bg-milestone shadow-[0_0_24px_rgb(255_194_14/0.35)]" />
        <table className="relative w-full border-collapse">
          <caption className="sr-only">{t.gantry}</caption>
          <thead>
            <tr className="text-left text-[0.72rem] font-bold text-sign-ink">
              <th scope="col" className="w-12 py-1 pl-3"><span className="sr-only">{t.rank}</span></th>
              <th scope="col" className="py-1 pr-2">{t.destination}</th>
              <th scope="col" className="whitespace-nowrap py-1 pr-4 text-right">{t.keptHead}</th>
            </tr>
          </thead>
          <tbody>
            {options.map((o, i) => {
              const lit = o.market === pick
              const name = mandiName(o.market, lang, namesHi)
              const est = o.distance_how === 'estimate'
              const stale = ageDays(o.date, today) > STALE_DAYS
              const deg = origin ? bearing(origin, o) : 0
              const ink = lit ? 'text-asphalt' : ''
              const sub = lit ? 'text-asphalt/80' : 'text-sign-ink'
              // the lane line under the row: solid when the road km are measured, dashed when estimated
              const line = `${est ? 'border-dashed' : 'border-solid'} ${lit ? 'border-asphalt/45' : 'border-reflect/40'}`
              return (
                <tr key={o.market} data-flip-id={o.market} data-lit={lit} className={`align-top ${ink}`}>
                  <td className={`border-b-2 py-3 pl-3 ${line}`}>
                    <Milestone n={i + 1} lit={lit} />
                  </td>
                  <th scope="row" className={`border-b-2 py-2.5 pr-2 text-left font-normal ${line}`}>
                    <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                      <span className="flex items-center gap-1.5 text-[1.125rem] font-extrabold leading-tight sm:text-[1.25rem]">
                        <Icon name={o.road_km < 1 ? 'pin' : 'arrow'} turn={o.road_km < 1 ? 0 : deg} className="size-[18px]" />
                        <span className="sr-only">{origin ? `${t.toward(compass(deg, lang))}, ` : ''}</span>
                        {name}
                      </span>
                      <span className="text-[1rem] font-bold">· {num(o.road_km)} {t.km}{est ? ` (${t.est})` : ''}</span>
                      {lit && <span className="rounded-[3px] bg-asphalt px-1.5 py-px text-[0.7rem] font-bold text-milestone">{t.advised}</span>}
                    </span>
                    <span className={`mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[0.8125rem] ${sub}`}>
                      <span>{t.price} {rupees(o.modal_price)}</span>
                      <span>−{rupees(o.transport_per_qtl + o.charges_per_qtl)} {t.charges}</span>
                      <span>{vehicleName(o.vehicle, lang)}{o.trips > 1 ? ` ×${o.trips}` : ''}</span>
                      <span className={`plate ${stale ? '!bg-transparent outline-dashed outline-[1.5px] -outline-offset-[1.5px] ' + (lit ? '!text-asphalt outline-asphalt' : '!text-reflect outline-reflect') : ''}`}>
                        {day(o.date, lang)}{stale ? ` · ${t.older}` : ''}
                      </span>
                    </span>
                    {o.unusual_price && (
                      <span className="mt-1.5 inline-flex items-center gap-1.5 rounded-[4px] bg-beacon px-1.5 py-0.5 text-[0.75rem] font-bold text-asphalt">
                        <Icon name="warn" className="size-3.5" />{lit ? t.checkPrice : t.notAdvised}
                      </span>
                    )}
                    {/* most mandis publish no arrivals: say so in the trip plan, not on every row */}
                    <ArrivalComparison arrivals={o.arrivals ?? undefined} qty={qty} planLink={planLink} />
                  </th>
                  <td className={`border-b-2 py-2.5 pr-4 text-right ${line}`}>
                    <span className="block text-[1.375rem] font-extrabold leading-none tracking-[-0.01em] sm:text-[1.625rem]">{rupees(o.net_per_qtl)}</span>
                    <span className={`mt-1 block whitespace-nowrap text-[0.75rem] font-semibold ${sub}`}>{t.kept}</span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1.5 px-5 pt-3 text-[0.75rem] text-sign-ink">
        <li className="flex items-center gap-1.5"><i aria-hidden="true" className="inline-block w-6 border-b-2 border-solid border-reflect/70" />{t.legendRoad}</li>
        <li className="flex items-center gap-1.5"><i aria-hidden="true" className="inline-block w-6 border-b-2 border-dashed border-reflect/70" />{t.legendEst}</li>
        <li className="flex items-center gap-1.5"><i aria-hidden="true" className="inline-block h-3 w-5 rounded-[2px] outline-dashed outline-[1.5px] outline-reflect" />{t.legendStale}</li>
      </ul>
      {footer && <div className="px-5 pt-2">{footer}</div>}
    </Sign>
  )
}
