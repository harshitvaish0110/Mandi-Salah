// "My Mandi": the farmer's own crop, load and place, their past answers and the sales they record, kept on this phone
// (localStorage).
// Signed in with Google, the same details are also kept on our server (under a hash of the account ID; no name or
// email), so every phone where the farmer signs in shows them. Nothing else is sent except the question itself.
import { mergeWatches, type Watch } from './watch'
import { eraseMy, loadMy, saveMy, signInGoogle, type Advice, type AnswerLang, type Slots } from './api'

/** qtl: the load in quintals; since: when this load was saved (sales after it count against it) */
export interface Mine { slots: Partial<Slots>; lat?: number; lon?: number; place: string; lang: AnswerLang; qtl?: number; since?: number }
/** a sale the farmer recorded, typed or from a checked slip: every figure is theirs (paid and freight are optional) */
export interface Sale { id: string; at: string; crop: string; qty: number; rate: number; mandi: string; paid?: number; freight?: number; saved: number }
/** net: the advised take-home a quintal (the purchase centre's when that is the advice), kept here so a sale can be set
 *  against it after the server's own copy of the answer is gone */
export interface Past { id: string; q?: string; at: string; crop: string; qty?: number; place: string; action: string; best?: string; net?: number }
/** everything My Mandi keeps; mineAt is when the crop, load and place were last saved or removed, so the newest wins */
export interface Doc { mine: Mine | null; mineAt: number; past: Past[]; sales: Sale[]; gone: string[]; watches?: Watch[] }
export interface Account { token: string; name: string }

const MINE = 'my-mandi', PAST = 'my-mandi-history', AT = 'my-mandi-at', ACCOUNT = 'my-mandi-account'
const SALES = 'my-mandi-sales', GONE = 'my-mandi-sales-gone'
const MAX_SALES = 50
const read = <T,>(key: string, empty: T): T => { try { return JSON.parse(localStorage.getItem(key) ?? '') as T } catch { return empty } }
const write = (key: string, v: unknown) => { try { localStorage.setItem(key, JSON.stringify(v)) } catch { /* private mode */ } }
const drop = (key: string) => { try { localStorage.removeItem(key) } catch { /* private mode */ } }
const status = (e: unknown) => (e as { status?: number }).status

export const placeOf = (a: Advice) => a.slots.village || a.slots.district || a.facts.origin?.label || ''

export const getMine = () => read<Mine | null>(MINE, null)
export const pastAnswers = () => read<Past[]>(PAST, [])
export const getAccount = () => read<Account | null>(ACCOUNT, null)
export const getSales = () => read<Sale[]>(SALES, [])
const gone = () => read<string[]>(GONE, [])
const WATCHES = 'my-mandi-watches'
let memoryWatches: Watch[] = []
export const watchedCrops = () => mergeWatches(read<Watch[]>(WATCHES, memoryWatches))
function writeWatches(list: Watch[]) {
  memoryWatches = list
  write(WATCHES, list)
  window.dispatchEvent(new Event('mandi-watches-changed'))
}
export function updateWatch(watch: Watch) {
  writeWatches(mergeWatches(watchedCrops(), [{ ...watch, updated: Date.now() }]))
  push()
}

const doc = (): Doc => ({ mine: getMine(), mineAt: read<number>(AT, 0), past: pastAnswers(), sales: getSales(), gone: gone(), watches: watchedCrops() })

// signed in: each change on this phone is copied to the server too (if one fails, the next change copies it)
function push() {
  const acc = getAccount()
  if (acc) saveMy(acc.token, doc()).catch((e) => { if (status(e) === 401) drop(ACCOUNT) })
}

export function forgetMine() { drop(MINE); write(AT, Date.now()); push() }

/** save an answer's question (crop, load, place, vehicle, variety, own transport cost) as My Mandi */
export function saveMine(a: Advice, since = Date.now()) {
  const { crop, variety, quantity, unit, village, district, vehicle, transport_x, storage_exposure } = a.slots
  const o = a.facts.origin
  const pin = o && !(village || district) ? { lat: o.lat, lon: o.lon } : {}
  write(MINE, { slots: { crop, variety, quantity, unit, village, district, vehicle, transport_x, storage_exposure }, ...pin,
                place: placeOf(a), lang: a.answer.lang, qtl: a.facts.qty_qtl, since } satisfies Mine)
  write(AT, Date.now())
  push()
}

/** the farmer's own transport cost, as a multiple of our estimate, kept for every later answer (the load is unchanged) */
export function setTransport(x: number) {
  const m = getMine()
  if (!m) return
  write(MINE, { ...m, slots: { ...m.slots, transport_x: x } } satisfies Mine)
  write(AT, Date.now())
  push()
}

export function addSale(s: Omit<Sale, 'id' | 'saved'>) {
  const id = globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`
  write(SALES, [{ ...s, id, saved: Date.now() }, ...getSales()].slice(0, MAX_SALES))
  push()
}

/** removed here and, through the list of removed ids, on every other phone too */
export function removeSale(id: string) {
  write(SALES, getSales().filter((x) => x.id !== id))
  write(GONE, [id, ...gone().filter((x) => x !== id)].slice(0, 100))
  push()
}

/** the saved load, what has been sold of it since it was saved (this crop), and what is left; null if the load is unknown */
export function leftOf(m: Mine | null) {
  // Older profiles kept the entered quantity and unit, before saving the engine's qtl total.
  const factors: Record<string, number> = { qtl: 1, kg: 0.01, tonne: 10, bag: 0.5 }
  const factor = factors[m?.slots.unit || 'qtl']
  const load = m?.qtl ?? (m?.slots.quantity && factor ? m.slots.quantity * factor : undefined)
  if (!m || !load) return null
  const sold = getSales().filter((s) => s.crop === m.slots.crop && s.saved >= (m.since ?? 0)).reduce((t, s) => t + s.qty, 0)
  return { load, sold, left: Math.max(0, Math.round((load - sold) * 100) / 100) }
}

const same = (x: Past, p: Past) => x.id === p.id || (x.at === p.at && x.crop === p.crop && x.qty === p.qty && x.place === p.place)

/** every answer opened on this phone, newest first (20 kept); the same question on the same day keeps only the latest */
export function remember(a: Advice) {
  const f = a.facts
  const net = f.action === 'sell_msp' && f.msp_centre ? f.msp_centre.net_per_qtl : f.options?.find((o) => o.market === f.best_mandi)?.net_per_qtl
  const p: Past = { id: a.id, q: a.q, at: f.today, crop: f.crop, qty: f.qty_qtl, place: placeOf(a), action: f.action, best: f.best_mandi,
                    ...(net != null ? { net } : {}) }
  const old = pastAnswers()
  const next = [p, ...old.filter((x) => !same(x, p))].slice(0, 20)
  if (JSON.stringify(next) === JSON.stringify(old)) return
  write(PAST, next)
  push()
}

/** two copies as one: the later-saved crop, load and place (a removal counts), and each past answer once, 20 newest */
export function merge(a: Doc, b: Doc): Doc {
  const past: Past[] = []
  const all = [...a.past, ...(Array.isArray(b.past) ? b.past : [])].filter((p) => typeof p?.at === 'string')
  for (const p of all.sort((x, y) => y.at.localeCompare(x.at)))
    if (past.length < 20 && !past.some((x) => same(x, p))) past.push(p)
  // sales: each once, minus any removed on either phone, newest first
  const goneIds = new Set([...(a.gone ?? []), ...(Array.isArray(b.gone) ? b.gone : [])])
  const sales: Sale[] = []
  for (const s of [...(a.sales ?? []), ...(Array.isArray(b.sales) ? b.sales : [])].filter((s) => typeof s?.id === 'string'))
    if (!goneIds.has(s.id) && !sales.some((x) => x.id === s.id)) sales.push(s)
  sales.sort((x, y) => y.at.localeCompare(x.at) || y.saved - x.saved)
  const rest = { past, sales: sales.slice(0, MAX_SALES), gone: [...goneIds].slice(0, 100), watches: mergeWatches(a.watches, b.watches) }
  return (b.mineAt ?? 0) > a.mineAt ? { mine: b.mine ?? null, mineAt: b.mineAt, ...rest } : { mine: a.mine, mineAt: a.mineAt, ...rest }
}

/** writes a copy to this phone; true if anything changed */
function setDoc(d: Doc) {
  const before = JSON.stringify(doc())
  if (d.mine) write(MINE, d.mine)
  else drop(MINE)
  write(AT, d.mineAt)
  write(PAST, d.past)
  write(SALES, d.sales)
  write(GONE, d.gone)
  if (JSON.stringify(watchedCrops()) !== JSON.stringify(d.watches ?? [])) writeWatches(d.watches ?? [])
  return JSON.stringify(doc()) !== before
}

/** sign in with Google's ID token: this phone's copy and the server's become one, kept on both */
export async function signIn(credential: string) {
  const r = await signInGoogle(credential)
  write(ACCOUNT, { token: r.token, name: r.name } satisfies Account)
  if (r.data) setDoc(merge(doc(), r.data as Doc))
  push()
}

/** signed in: take what other phones saved (copied back only when something changes here); true if anything changed */
export async function pull() {
  const acc = getAccount()
  if (!acc) return false
  try {
    const { data } = await loadMy(acc.token)
    return data ? setDoc(merge(doc(), data as Doc)) : false
  } catch (e) {
    if (status(e) === 401) drop(ACCOUNT)
    return false
  }
}

export const signOut = () => drop(ACCOUNT)

/** delete the server's copy and sign out; this phone keeps its own until removed here */
export async function eraseAccount() {
  const acc = getAccount()
  if (acc) await eraseMy(acc.token)
  drop(ACCOUNT)
}
