import type { Option } from './api'

export interface BuyerAgreement {
  id: number
  name: string
  quantity: number
  price: number
  transport: number
  otherCosts: number
}

type Costs = Partial<Pick<BuyerAgreement, 'transport' | 'otherCosts'>>
type Offer = Pick<BuyerAgreement, 'quantity' | 'price'> & Costs

// Keep decimal weights exact so three 0.1-qtl agreements can fill a 0.3-qtl load.
function decimal(value: number) {
  const [digits, exponent = '0'] = String(value).split('e')
  const places = (digits.split('.')[1]?.length ?? 0) - Number(exponent)
  return { integer: BigInt(digits.replace('.', '')), places }
}

function scaled(value: ReturnType<typeof decimal>, places: number) {
  return value.integer * 10n ** BigInt(places - value.places)
}

export function agreementPaise({ quantity, price }: Offer): number | null {
  if (!Number.isFinite(quantity) || quantity <= 0 || !Number.isFinite(price) || price <= 0) return null
  const rate = decimal(price)
  if (rate.places > 2) return null
  const weight = decimal(quantity)
  const places = Math.max(0, weight.places)
  const divisor = 10n ** BigInt(places)
  // Each buyer's payable amount is rounded once to the nearest paisa.
  const paise = Number((scaled(weight, places) * scaled(rate, 2) + divisor / 2n) / divisor)
  return Number.isSafeInteger(paise) ? paise : null
}

function costPaise(rupees: number) {
  if (!Number.isFinite(rupees) || rupees < 0) return null
  const amount = decimal(rupees)
  if (amount.places > 2) return null
  const paise = Number(scaled(amount, 2))
  return Number.isSafeInteger(paise) ? paise : null
}

export function agreementCostsPaise({ transport = 0, otherCosts = 0 }: Costs) {
  const fare = costPaise(transport)
  const other = costPaise(otherCosts)
  if (fare === null || other === null || !Number.isSafeInteger(fare + other)) return null
  return fare + other
}

export function agreementAmountsPaise(buyer: Offer) {
  const gross = agreementPaise(buyer)
  const costs = agreementCostsPaise(buyer)
  if (gross === null || costs === null) return null
  return { gross, costs, net: gross - costs }
}

export function buyerTotals(load: number, buyers: readonly Offer[]) {
  if (!Number.isFinite(load) || load <= 0) return null
  const capacity = decimal(load)
  let places = Math.max(capacity.places, 0)
  let remaining = scaled(capacity, places)
  let gross = 0
  let costs = 0
  for (const buyer of buyers) {
    const amounts = agreementAmountsPaise(buyer)
    if (!amounts) return null
    const weight = decimal(buyer.quantity)
    if (weight.places > places) {
      remaining *= 10n ** BigInt(weight.places - places)
      places = weight.places
    }
    remaining -= scaled(weight, places)
    gross += amounts.gross
    costs += amounts.costs
    if (remaining < 0n || !Number.isSafeInteger(gross) || !Number.isSafeInteger(costs)) return null
  }
  return { remaining: Number(`${remaining}e-${places}`), gross: gross / 100, costs: costs / 100, net: (gross - costs) / 100 }
}

function nearestPaisa(rupees: number) {
  const value = decimal(rupees)
  if (value.places <= 2) return scaled(value, 2)
  const divisor = 10n ** BigInt(value.places - 2)
  const half = divisor / 2n
  return (value.integer + (value.integer < 0n ? -half : half)) / divisor
}

export function takeHomeDifference(buyerPlan: number, allMandi: number) {
  if (!Number.isFinite(buyerPlan) || !Number.isFinite(allMandi)) return null
  const paise = Number(nearestPaisa(buyerPlan) - nearestPaisa(allMandi))
  return Number.isSafeInteger(paise) ? paise / 100 : null
}

type MandiQuote = Pick<Option, 'market' | 'date' | 'net_total' | 'unusual_price'>

export function wholeLoadEstimate(confirmedNet: number, remaining: number, options: readonly MandiQuote[]) {
  let best: MandiQuote | undefined
  if (remaining > 0) {
    for (const option of options) {
      if (!option.unusual_price && Number.isFinite(option.net_total) && (!best || option.net_total > best.net_total)) best = option
    }
    if (!best) return null
  }
  // Add the two displayed amounts in paise, including any loss on the mandi sale.
  const mandiPaise = nearestPaisa(best?.net_total ?? 0)
  const totalPaise = Number(nearestPaisa(confirmedNet) + mandiPaise)
  if (!Number.isSafeInteger(totalPaise)) return null
  return { best, mandiNet: Number(mandiPaise) / 100, total: totalPaise / 100 }
}

export const buyerKey = (planId: string) => 'mandi-buyer-confirmation:' + planId

function normalizedBuyer({ id, name, quantity, price, transport = 0, otherCosts = 0 }: BuyerAgreement): BuyerAgreement {
  return { id, name, quantity, price, transport, otherCosts }
}

function storedBuyers(planId: string, load: number): BuyerAgreement[] {
  const raw = localStorage.getItem(buyerKey(planId))
  if (!raw) return []
  let value
  try { value = JSON.parse(raw) } catch { return [] }
  // Older plans saved one unnamed buyer. Preserve that entry when further buyers are added.
  const rows = Array.isArray(value) ? value : [{ ...value, id: 1, name: '' }]
  const ids = new Set<number>()
  const buyers: BuyerAgreement[] = []
  for (const row of rows) {
    if (!row || !Number.isSafeInteger(row.id) || row.id < 1 || ids.has(row.id) || typeof row.name !== 'string') {
      return []
    }
    ids.add(row.id)
    buyers.push(normalizedBuyer(row))
  }
  return buyerTotals(load, buyers) ? buyers : []
}

export function readConfirmations(planId: string, load: number) {
  try { return storedBuyers(planId, load) } catch { return [] }
}

export async function saveConfirmations(planId: string, load: number, previous: BuyerAgreement[], next: BuyerAgreement[]) {
  const key = buyerKey(planId)
  const save = async () => {
    const current = storedBuyers(planId, load)
    if (JSON.stringify(current) !== JSON.stringify(previous.map(normalizedBuyer))) return { buyers: current, changed: true }
    const buyers = next.map(normalizedBuyer)
    if (!buyerTotals(load, buyers)) throw new Error('Invalid buyer quantities, prices or costs')
    if (buyers.length) localStorage.setItem(key, JSON.stringify(buyers))
    else localStorage.removeItem(key)
    return { buyers, changed: false }
  }
  // Two tabs can confirm portions of the same load before either sees the other's storage event.
  return globalThis.navigator?.locks ? navigator.locks.request(key, save) : save()
}
