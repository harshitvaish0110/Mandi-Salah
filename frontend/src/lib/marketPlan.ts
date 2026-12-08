import type { Advice, Dashboard, Facts, Option, Slots } from './api'

// slip: the engine's entry-slip test against UP's latest prices for the same class (the backend sets it)
export type MarketPoint = Dashboard['map'][number] & { classes?: Record<string, number>; slip?: boolean }
export type Start = { district: string; village: string; lat?: number; lon?: number; quantity: string;
  unit: string; vehicle: string; variety: string; transport_x?: number | null; storage_exposure?: Slots['storage_exposure'] }
export type MarketPlan = { crop: string; today: string; origin: NonNullable<Facts['origin']>; facts: Facts | null;
  nearby: (MarketPoint & { road_km: number; distance_how: string; unusual: boolean })[]; names_hi: Record<string, string> }
export type Choice = MarketPoint & { key: string; buyer: 'mandi' | 'centre'; distance?: number; estimated?: boolean;
  arrivals?: Option['arrivals'];
  transport?: number; net?: number; trips?: number; comparable?: string; official?: boolean; advised?: boolean }
export type MarketSort = 'name' | 'recommended' | 'distance' | 'price' | 'net' | 'fare'

export const emptyStart: Start = { district: '', village: '', quantity: '', vehicle: '', unit: 'qtl', variety: '' }

export function startFromSlots(slots: Partial<Slots>, pin?: { lat: number; lon: number } | null): Start {
  return { district: slots.district ?? '', village: slots.village ?? '', quantity: slots.quantity?.toString() ?? '',
    vehicle: slots.vehicle ?? '', unit: slots.unit || 'qtl', variety: slots.variety || '', transport_x: slots.transport_x, storage_exposure: slots.storage_exposure,
    ...(pin ? { lat: pin.lat, lon: pin.lon } : {}) }
}

export function startFromAnswer(a: Advice): Start {
  const o = a.facts.origin
  return startFromSlots(a.slots, o && ['whatsapp','device'].includes(o.how) ? o : null)
}

export async function getMarketPlan(crop: string, start: Start, signal: AbortSignal): Promise<MarketPlan> {
  const body = { ...start, crop, quantity: start.quantity ? Number(start.quantity) : null,
    vehicle: start.vehicle || null, variety: start.variety || null }
  const response = await fetch('/api/market-plan', { method: 'POST', signal, headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body) })
  if (!response.ok) throw new Error(String(response.status))
  return response.json()
}

export function menuRows(d: Dashboard, plan?: MarketPlan): Choice[] {
  if (!plan) return d.map.map(p => ({ ...p, key: p.market, buyer: 'mandi', unusual: p.unusual || !!p.slip }))
  if (!plan.facts) return plan.nearby.map(p => ({ ...p, key: p.market, buyer: 'mandi',
    below_gap: null, low_gap: null, unusual: !!p.unusual, distance: p.road_km, estimated: p.distance_how === 'estimate' }))
  const f = plan.facts
  const rows: Choice[] = (f.options ?? []).map(o => ({
    key: o.market, buyer: 'mandi', market: o.market, district: o.district, lat: o.lat, lon: o.lon, date: o.date,
    price: o.modal_price, unusual: o.unusual_price, below_gap: null, low_gap: null, arrivals: o.arrivals,
    distance: o.road_km, estimated: o.distance_how === 'estimate', transport: o.transport, net: o.net_total, trips: o.trips,
    classes: o.cls ? { [o.cls]: o.modal_price } : {}, comparable: f.compared?.en, advised: f.best_mandi === o.market && ['move','sell_here'].includes(f.action),
  }))
  const c = f.msp_centre
  if (c?.centre && f.qty_qtl) rows.push({
    key: 'centre:'+c.centre.name, buyer: 'centre', market: c.centre.name, district: c.centre.place || '',
    lat: c.centre.lat, lon: c.centre.lon, price: c.msp, date: '', official: true, unusual: false, below_gap: null, low_gap: null,
    distance: c.road_km ?? c.km, estimated: true, transport: c.transport_total, net: (c.net_total ?? c.net_per_qtl*f.qty_qtl), advised: f.action === 'sell_msp',
  })
  return rows
}

export function sortedChoices(rows: Choice[], sort: MarketSort, lang: string): Choice[] {
  const value = (r: Choice) => {
    if (sort === 'price') return -r.price
    if (sort === 'distance') return r.distance ?? Infinity
    if (sort === 'fare') return r.transport ?? Infinity
    if (sort === 'net' || sort === 'recommended') return -(r.net ?? -Infinity)
    return 0
  }
  // a price that looks like an entry slip never leads a list ranked by money (the engine never advises one)
  const money = sort === 'price' || sort === 'net' || sort === 'fare'
  return [...rows].sort((a,b) => (sort === 'recommended' ? Number(!!b.advised)-Number(!!a.advised)
    || Number(a.unusual)-Number(b.unusual) : money ? Number(a.unusual)-Number(b.unusual) : 0)
    || value(a)-value(b) || a.market.localeCompare(b.market,lang))
}
