// Shapes returned by the FastAPI backend (backend/app/main.py). Every number on screen comes from these.

export type AnswerLang = 'hi' | 'awadhi' | 'bhojpuri' | 'en'
export type Action = 'move' | 'sell_here' | 'hold' | 'store' | 'sell_msp' | 'no_price' | 'no_location' | 'msp_only'

export interface Arrivals {
  typical_qtl: number
  days: number
  first_date: string
  last_date: string
  source: string
  reported_product?: { en: string; hi: string }
  above_typical: boolean
}

export interface Option {
  arrivals?: Arrivals | null
  cls?: string
  market: string
  date: string
  district: string
  lat: number
  lon: number
  geocode_source?: string
  modal_price: number
  road_km: number
  distance_how: 'road' | 'estimate'
  vehicle: string
  trips: number
  transport: number
  gross?: number
  commission?: number
  handling?: number
  net_per_qtl: number
  net_total: number
  transport_per_qtl: number
  charges_per_qtl: number
  unusual_price: boolean
  varieties: string[]
  source: string
}

export interface CalendarDay { date: string; p10: number; p50: number; p90: number; samples: number }

export interface Calendar {
  market: string
  anchor_price: number
  anchor_date: string
  recent: { date: string; price: number }[]
  days: CalendarDay[]
  sell_window: string[]
}

type Words = { en: string; hi: string }

export interface Msp {
  known: boolean
  has_msp: boolean
  msp_rs_per_qtl?: number
  season?: string
  buying?: 'centres' | 'pss' | 'cci' | 'none'
  status?: 'open' | 'upcoming' | 'over' | 'no_dates' | 'not_here' | 'by_district'
  procurement_open?: boolean
  window?: { region?: string; start?: string; end?: string; source?: string; source_url?: string } | null
  usual?: Words | null
  allowance_rs_per_qtl?: number
  quality?: { moisture_max_pct?: number; more?: Words } | null
  centres?: { portal: string; portal_url: string; register_url?: string; helpline: string; payment_hours: number
    needs?: Words; farmer_id?: Words; finder_url?: string; source_url?: string } | null
  last_season?: string | null
  last_season_url?: string | null
  schemes?: string[]
  scheme_info?: Record<string, { name: Words; office: Words; reported: Words; source: string; source_url: string; verify?: boolean }>
  pss?: { portal: string; portal_url: string } | null
  pulses_full?: boolean
  note?: string
  source?: string
  source_url?: string
  verify?: boolean
}

/** Selling at a government purchase centre at MSP against the mandi sale advised (only while buying is open). */
export interface MspCentre {
  vehicle?: string
  transport_total?: number; net_total?: number; road_km?: number
  msp: number; allowance: number; transport_per_qtl: number; km: number; km_from: string | null; net_per_qtl: number
  mandi: string; mandi_price: number; mandi_net_per_qtl: number; gain_per_qtl: number; gain_total: number
  /** the nearest centre on UP's public list (names are in Hindi only); null when the nearest mandi stands in */
  centre?: { name: string; agency: string; block: string; place: string; location: string; address: string
    lat: number; lon: number } | null
}

export type StorageExposure = 'covered' | 'exposed'
export interface HoldWeather {
  status: 'rain' | 'clear' | 'unavailable'
  source: string
  from_date: string
  to_date: string
  risk_date?: string
  rain_mm?: number
  effect: 'sell' | 'conditional' | 'protected' | 'none'
}

export interface Facts {
  action: Action
  crop: string
  today: string
  qty_qtl?: number
  origin?: { lat: number; lon: number; label: string; how: string } | null
  window_days?: number
  best_mandi?: string
  compare_mandi?: string
  gain_per_qtl?: number
  gain_total?: number
  msp: Msp
  msp_centre?: MspCentre | null
  /** the purchase centre the answer names (also for an MSP-only question with a place), km estimated */
  centre_near?: { name: string; block: string; place: string; address: string; lat: number; lon: number; km: number } | null
  msp_gap?: number
  source?: string
  price_date?: string
  assumed?: boolean
  vehicle_assumed?: boolean
  transport_x?: number | null
  distance_estimated?: boolean
  price_check?: boolean
  options?: Option[]
  fleet?: Record<string, number>          // vehicle -> quintals a trip (costs.yaml)
  hold_weather?: HoldWeather
  hold_days?: number
  p10?: number
  p50?: number
  p90?: number
  hold_cost?: number
  hold_wins?: number
  outlook_samples?: number
  outlook_pooled?: boolean
  calendar?: Calendar | null
  variety?: string | null                       // the farmer's variety (a catalogue key), if they named one
  variety_found?: boolean | null                // compared on it (true), not reported nearby (false), none named (null)
  compared?: { en: string; hi: string }         // the price class compared, in words: "Desi · FAQ"
  compared_variety?: { en: string; hi: string }
  nearby_varieties?: string[]
}

export interface Slots {
  language: AnswerLang
  intent: string
  crop: string | null
  variety: string | null
  quantity: number | null
  unit: string | null
  village: string | null
  district: string | null
  vehicle: string | null
  transport_x?: number | null   // the farmer's own transport cost, as a multiple of our estimate
  storage_exposure?: StorageExposure | null
  parser: 'llm' | 'rules'
  also?: AlsoLoad[]             // the other crops named in the same question
}

export interface AlsoLoad { crop: string; variety: string | null; quantity: number | null; unit: string | null }
/** Another crop of the same question: with a load, its own answer (id, link, first sentence); without, asked for. */
export interface AlsoAnswer extends AlsoLoad { id?: string; q?: string; action?: string; lead?: string }

export interface Advice {
  status?: 'ok'
  id: string
  query?: string | null
  channel?: string
  model?: string | null  // what read the words: the LLM's name, or "rules"
  slots: Slots
  facts: Facts
  answer: { lang: AnswerLang; text: string; part_texts?: string[]; wording_reviewed: boolean; rephrased_by_llm: boolean
    dialect_fallback?: boolean
    voice_text?: string }  // numbers and dates as words, for text-to-speech
  names_hi: Record<string, string>
  q?: string          // the question itself, carried in the link so the answer can be rebuilt after a restart
  rebuilt?: boolean   // this answer was worked out again from its link: the saved one went with a restart
  also?: AlsoAnswer[] // the other crops of the question
  combined?: Combined // every crop of the question together: each alone, the total, the best plan
}

export interface PlanRow { crop: string; qty_qtl: number; place: string; kind: 'mandi' | 'centre'; km: number; price: number
  gross: number; charges: number; transport: number; net: number }
export interface PlanTrip { place: string; kind: 'mandi' | 'centre'; km: number; vehicle: string; trips: number; qty_qtl: number
  transport: number; crops: string[] }
export interface Plan { total: number; rows: PlanRow[]; trips: PlanTrip[] }
export interface Combined { plan: Plan; alone: Plan; plans_checked: number; qty_qtl: number; gain_vs_alone: number
  differs: boolean; left_out: { crop: string; why: string }[]; assumed: boolean }

export interface NeedMore {
  status: 'need_more'
  missing: ('crop' | 'quantity' | 'location')[]
  slots: Slots
  districts: { en: string; hi: string }[]
}

export interface AskBody {
  text?: string
  slots?: Partial<Slots>
  lat?: number
  lon?: number
  lang?: AnswerLang
  channel?: string
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...init })
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}))
    throw Object.assign(new Error(typeof detail?.detail === 'string' ? detail.detail : `Server answered ${res.status}`), { status: res.status })
  }
  return res.json() as Promise<T>
}

export const ask = (body: AskBody) =>
  call<Advice | NeedMore>('/api/ask', { method: 'POST', body: JSON.stringify(body) })

export const getAnswer = (id: string, lang?: AnswerLang, q?: string) => {
  const qs = new URLSearchParams({ ...(lang ? { lang } : {}), ...(q ? { q } : {}) }).toString()
  return call<Advice>(`/api/answer/${encodeURIComponent(id)}${qs ? `?${qs}` : ''}`)
}

export interface RemainingMandis {
  quantity_qtl: number
  today: string
  full_load_mandi: Pick<Option, 'market' | 'date' | 'net_total'> | null
  reason?: 'no_location'
  compared: Words | null
  variety_found: boolean | null
  options: (Option & { commission: number; handling: number; gross: number })[]
  names_hi: Record<string, string>
}

export function getRemainingMandis(id: string, quantity: number, signal: AbortSignal) {
  return call<RemainingMandis>(`/api/answer/${encodeURIComponent(id)}/remaining-mandis`, {
    method: 'POST', signal, body: JSON.stringify({ quantity_qtl: quantity }),
  })
}

/** A follow-up: a change of one thing comes back as a new answer to open; a question about this answer as one of its
 *  own checked parts, picked by the AI (by: 'llm') or by keyword rules. */
export type FollowReply = { kind: 'topic'; topic: string; parts: string[]; lang: AnswerLang; text: string; voice_text: string
  by: 'llm' | 'rules'; model: string }
export const followup = (body: { id: string; q?: string; text: string; lang?: AnswerLang }) =>
  call<FollowReply | { kind: 'answer'; id: string; q: string; changed: string[] }>('/api/followup',
    { method: 'POST', body: JSON.stringify(body) })

/** An answer's page, with its question in the link (?q=) so the link still works after the server restarts. */
export const answerHref = (a: { id: string; q?: string }) => `/answer/${a.id}${a.q ? `?q=${encodeURIComponent(a.q)}` : ''}`

export const health = () => call<{ ok: boolean; latest_price_date: string | null }>('/api/health')


interface Nearby { commodity: string; variety: string; market: string; district: string; date: string; modal_price: number;
  nearby_median: number; peers: number; ratio: number; scope?: 'nearby' | 'up' }

export interface Dashboard {
  crop: string
  crops: string[]
  today: string
  since: string
  days: number
  latest_price_date: string | null
  source: string
  msp: { has_msp: boolean; msp: number | null; season: string | null; note: string; buying_open: boolean; sales: number;
    median_price: number | null; below?: number; mandis_below?: number; median_gap?: number }
  below_msp: { crop: string; market: string; district: string; date: string; variety: string; modal_price: number;
    msp: number; gap: number; pct_below: number; buying_until: string | null }[]
  low: (Nearby & { gap: number; pct_below: number })[]
  unusual: Nearby[]
  reporting: { date: string; collected: boolean; mandis: number; rows: number; crops: Record<string, number> }[]
  map: { market: string; district: string; lat: number; lon: number; below_gap: number | null; low_gap: number | null;
    unusual: boolean; price: number; date: string; slip?: boolean }[]
  arrivals?: Record<string, {
    weeks: { week: number; rel: number }[]
    this_week: number
    next4_rel: number
    surge_weeks: number[]
    history: [string, string]
    mandis: number
    hot_mandis: { market: string; ratio: number }[]
  }>
  names_hi: Record<string, string>
}

export const getDashboard = (crop: string, days = 7) => call<Dashboard>(`/api/dashboard?days=${days}&crop=${crop}`)

export type SlipFields = Partial<Record<'weight_qtl' | 'rate_rs_per_qtl' | 'gross_rs' | 'commission_rs' | 'labour_rs' |
  'weighing_rs' | 'mandi_fee_rs' | 'other_rs' | 'net_rs', number | null> & Record<'crop_text' | 'mandi_text' | 'date_text', string | null>>
/** one sum on a sale slip, worked out by the server; ok: true adds up, false look into it, null for information */
export interface SlipCheck {
  key: string; ok: boolean | null; calc?: number; printed?: number; diff?: number; deductions?: number; pct?: number
  usual_pct?: number; per_qtl?: number; usual_per_qtl?: number; amount?: number; mandi?: string; mandi_hi?: string
  crop?: string; date?: string; price?: number; rate?: number; gap?: number; msp?: number; helpline?: string
}
export const checkSlip = (body: { image?: string; fields?: SlipFields }) =>
  call<{ fields: SlipFields; checks: SlipCheck[]; read_by: string | null; complaint: ComplaintPick | null; sale: SlipSale | null }>('/api/slip', { method: 'POST', body: JSON.stringify(body) })

/** the week in a few sentences: figures from the dashboard, wording by the LLM (or the fixed sentences: by = "rules") */
export interface Brief { text: string; by: string; since: string; today: string }
export const getBrief = (crop: string, lang: string) => call<Brief>(`/api/dashboard/brief?crop=${crop}&lang=${lang}`)

/** an official's question: the LLM (or keyword rules) picked the list and period; the rows are the dashboard's own */
export interface DashRow {
  market?: string; district?: string; date: string; variety?: string; modal_price?: number; msp?: number; gap?: number
  nearby_median?: number; ratio?: number; price?: number; mandis?: number; collected?: boolean
}
export interface DashAnswer {
  understood: { kind: 'below_msp' | 'low' | 'check' | 'prices' | 'reporting' | null; crop: string | null; district: string | null; days: number; by: string }
  rows: DashRow[]; total: number; since?: string; today?: string; names_hi?: Record<string, string>
}
export const askDashboard = (text: string) =>
  call<DashAnswer>('/api/dashboard/ask', { method: 'POST', body: JSON.stringify({ text }) })

/** a draft letter to the district officer about one flagged sale (by = "rules" or the LLM that polished the body) */
export interface Notice { text: string; by: string; district: string }
export const getNotice = (query: string, lang: string) => call<Notice>(`/api/dashboard/notice?${query}&lang=${lang}`)

/** a scheme question: one passage quoted word for word (picked by the LLM or keyword rules), or none: the helpline */
export interface SchemeSource { id: string; title: { en: string; hi: string }; publisher: string; official: boolean; date: string; url: string }
export interface SchemeAnswer { passage: (SchemeSource & { lang: string; quote: string }) | null; by: string; helpline: string }
export const askScheme = (text: string) => call<SchemeAnswer>('/api/schemes', { method: 'POST', body: JSON.stringify({ text }) })
export const listSchemes = () => call<SchemeSource[]>('/api/schemes')
/** the passages that name a crop, quoted as written (picked by code, for My Mandi) */
export const cropSchemes = (crop: string) =>
  call<(SchemeSource & { lang: string; quote: string })[]>(`/api/schemes?crop=${encodeURIComponent(crop)}`)
/** the sale as read off a checked slip by code, for My Mandi */
export interface SlipSale { crop: string | null; mandi: string | null; date: string | null; qty: number; rate: number; paid: number | null }
/** share a checked slip's charges with the officials' count: the server checks again and keeps rates and failed checks only */
export const shareSlip = (fields: SlipFields) =>
  call<{ shared: boolean }>('/api/slip/share', { method: 'POST', body: JSON.stringify({ fields }) })

/** charges on the slips farmers shared, by mandi, against the charges our sums assume (null without the database) */
export interface ChargeSummary { since: string; today: string; total: number; assumed: boolean
  overall: Record<'commission_pct' | 'labour_per_qtl' | 'weighing_per_qtl', { median: number | null; n: number; usual: number }>
  mandis: { mandi: string; mandi_hi: string; district: string | null; district_hi: string | null; n: number; charged_more: number
    below_report: number; commission_pct: number | null; labour_per_qtl: number | null; weighing_per_qtl: number | null }[] }
export const getChargeSummary = (days = 30) => call<ChargeSummary | null>(`/api/charges/summary?days=${days}`)

/** My Mandi on every phone: Google sign-in, then the copy kept on the server under our own token (lib/mine.ts) */
export const accountConfig = () => call<{ client_id: string; enabled: boolean }>('/api/me/config')
export const signInGoogle = (credential: string) =>
  call<{ token: string; name: string; data: unknown }>('/api/me', { method: 'POST', body: JSON.stringify({ credential }) })
const bearer = (token: string) => ({ 'Content-Type': 'application/json', Authorization: `Bearer ${token}` })
export const loadMy = (token: string) => call<{ data: unknown }>('/api/me', { headers: bearer(token) })
export const saveMy = (token: string, data: unknown) =>
  call<{ ok: boolean }>('/api/me', { method: 'PUT', headers: bearer(token), body: JSON.stringify({ data }) })
export const eraseMy = (token: string) => call<{ ok: boolean }>('/api/me', { method: 'DELETE', headers: bearer(token) })

export interface MandiView {
  mandi: { name: string; district: string; lat: number; lon: number }
  crop: string
  qty_qtl: number
  today: string
  prices: { date: string; variety: string; grade: string; min_price: number | null; max_price: number | null; modal_price: number }[]
  flags: { below_msp: Dashboard['below_msp']; low: Dashboard['low']; unusual: Dashboard['unusual'] }
  here: Option | null          // the farmer's load sold at this mandi
  advice: Facts                // compared with selling here: move elsewhere, or sell here
  plan: Facts | null           // the outlook where the load is sold here (null: no recent price here)
  msp: Msp | null
  names_hi: Record<string, string>
}

export const getMandi = (market: string, crop: string, qty: number) =>
  call<MandiView>(`/api/mandi/${encodeURIComponent(market)}?crop=${crop}&qty=${qty}`)

export interface BacktestStats {
  decisions: number
  mean_gain_per_qtl: number | null
  median_gain_per_qtl: number | null
  advice_differed: number
  mean_gain_when_differed: number | null
  median_gain_when_differed?: number | null
  share_differed_and_won: number | null
  share_differed_and_lost: number | null
  mean_gain_per_load: number | null
}

export type MlMethod = 'ours' | 'naive' | 'ml'
export interface MlCompare {
  generated_at: string
  period: [string, string]
  crops: string[]
  districts: string[]
  horizons: number[]
  methods: Record<MlMethod, { en: string; hi: string }>
  features: string[]
  retrain: { window: string; months: number; hyperparameters: Record<string, number | boolean> }
  run_seconds: number
  latest_price_date: string
  coverage_target: number
  interval_level: number
  intervals: { horizon: number; crop: string; interval: [number, number] | null }[]
  hold_horizon_days: number
  min_hold_win_share: number
  scores: {
    method: MlMethod; horizon: number; crop: string; n: number; coverage: number | null
    below_p10: number | null; above_p90: number | null; pinball: number | null; p50_error_pct: number | null
  }[]
  waiting: {
    method: MlMethod; crop: string; n: number; waits: number; mean_gain_rs_per_qtl: number | null
    mean_gain_when_waited: number | null; share_waits_won: number | null
  }[]
  verdict: {
    horizon: number; lowest_pinball: MlMethod[]; ml_beats_ours: boolean | null; ours_beats_ml: boolean | null
  }
  data: string
  era_split: string
  caveats: string[]
}

export interface Evidence {
  generated_at: string
  period: [string, string]
  step_days: number
  crops: string[]
  districts: string[]
  load: { qty_qtl: number; vehicle: string }
  baseline: string
  data: string
  assumptions: string
  caveats: string[]
  summary: { overall: BacktestStats; by_era?: Record<string, BacktestStats>; by_crop: Record<string, BacktestStats>; by_action: Record<string, BacktestStats>;
    by_district: Record<string, BacktestStats> } | null
  decisions: { crop: string; district: string; date: string; action: string; sold_at: string; sold_on: string;
    nearest: string; gain_per_qtl: number; hold_wins: number | null }[]
  all_gains_when_differed?: number[]
  transport_stress?: { what: string; assumed_vehicle: { key: string; base_trip_rs: number; per_km_rs: number };
    results: (BacktestStats & { transport_cost_x: number })[] }
  language_eval?: LanguageEval
  followup_eval?: FollowupEval
  ml_compare?: MlCompare
  more_crops?: { crops: string[]; period: [string, string]; skipped_typos: number
    summary: { overall: BacktestStats; by_crop: Record<string, BacktestStats> } | null }
}

type FollowRuns = Record<string, { n: number; rules: number; llm?: number; llm_fell_back?: number }>
export interface FollowupEval {
  generated_at: string
  set: string
  by_language: FollowRuns
  answered_by?: Record<string, number>
  first_run?: { generated_at: string; by_language: FollowRuns } | null
}

export interface LangTally { n: number; crop: number; quantity: number; place: number; language: number; all: number }
type LangRuns = Record<string, { rules: LangTally; llm?: LangTally; llm_fell_back?: number }>
export interface LanguageEval {
  generated_at: string
  set: string
  by_language: LangRuns
  answered_by?: Record<string, number>
  first_run?: { generated_at: string; by_language: LangRuns } | null
}

export const getEvidence = () => call<Evidence>('/api/evidence')

/** a complaint: the AI (or keyword rules) picks the problem and where; the offices and numbers come from a sourced list */
export interface ComplaintContact { id: string; name: string; phone: string | null; url: string | null; source: string; source_url: string | null; date: string; assumption: boolean
  template?: string        // the name with {district}, so a district picked on the page fills it in
  hours?: string | null }  // only hours a source states
/** the rule that settles the argument (official moisture limits; the Farmer ID rule and the registration link) */
export interface ComplaintNote { text: string; source: string; source_url?: string | null; link?: string; link_label?: string }
export interface ComplaintReply { problem: string; label: string; place: 'centre' | 'mandi' | 'unknown'; where: string; district: string | null; district_label: string | null
  contacts: ComplaintContact[]; keep: string; ask?: string; note?: ComplaintNote | null; by: string; lang: string; counted: boolean }
/** a checked sale slip handed over from /slip, in the browser only: its figures and the checks that failed */
/** a checked slip handed from /slip to /complaint, in the browser only: its figures and the checks that led to the complaint */
export interface ComplaintSlip { fields: SlipFields; failed: SlipCheck[] }
/** picked by code from a failed slip check: no words are sent */
export interface ComplaintPick { problem: string; place: 'centre' | 'mandi' | 'unknown'; district: string | null; because: string[] }
export const sendComplaint = (text: string, lang: string, pick?: ComplaintPick) =>
  call<ComplaintReply>('/api/complaint', { method: 'POST', body: JSON.stringify(pick
    ? { problem: pick.problem, place: pick.place, district: pick.district, lang, channel: 'slip' } : { text, lang }) })
export interface ComplaintSummary { since: string; today: string; total: number; labels: Record<string, { en: string; hi: string }>
  by_problem: { problem: string; n: number }[]; by_district: { district: string | null; hi: string | null; problem: string; n: number }[] }
export const getComplaintSummary = (days = 30) => call<ComplaintSummary | null>(`/api/complaints/summary?days=${days}`)

/** what farmers are asking: counts only (day, crop, district, channel, language) from the lasting database */
export interface QuestionSummary { today: string; weeks: number; weekly: { start: string; end: string; n: number }[]
  crops: { key: string | null; n: number; en?: string; hi?: string }[]; districts: { key: string | null; n: number; hi: string | null }[]
  channels: { key: string; n: number }[]; langs: { key: string | null; n: number }[]; kinds: { key: string; n: number }[]
  line: { text: string; by: string } }
export const getQuestionSummary = (lang: string, weeks = 8) => call<QuestionSummary | null>(`/api/questions/summary?weeks=${weeks}&lang=${lang}`)
