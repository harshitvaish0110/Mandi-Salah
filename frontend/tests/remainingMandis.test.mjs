import assert from 'node:assert/strict'
import test from 'node:test'
import { getRemainingMandis } from '../src/lib/api.ts'
import { buyerTotals, takeHomeDifference, wholeLoadEstimate } from '../src/lib/buyerConfirmation.ts'

const lucknow = { market: 'Lucknow', date: '2026-12-08', unusual_price: false, net_total: 20879.73 }
const buyers = [{ quantity: 50, price: 1400, transport: 1200, otherCosts: 300 },
  { quantity: 40, price: 1500, transport: 500, otherCosts: 200 }]

test('whole-load take-home combines buyer proceeds after expenses with the best eligible mandi net', () => {
  const totals = buyerTotals(120, buyers)
  assert.deepEqual(totals, { gross: 130000, costs: 2200, net: 127800, remaining: 30 })
  const rows = [{ ...lucknow, market: 'Flagged', unusual_price: true, net_total: 26000 },
    { ...lucknow, market: 'Near', net_total: 19000 }, lucknow]
  assert.deepEqual(wholeLoadEstimate(totals.net, totals.remaining, rows), { best: lucknow, mandiNet: 20879.73, total: 148679.73 })
  const edited = buyerTotals(120, [buyers[0], { ...buyers[1], transport: 0 }])
  assert.equal(wholeLoadEstimate(edited.net, edited.remaining, rows).total, 149179.73)
})

test('the buyer plan can pay more, less or the same as a whole-load mandi sale after costs', () => {
  const fullMandiNet = 85859.20
  for (const [otherCosts, difference] of [[200, 62820.53], [63020.53, 0], [63020.54, -0.01]]) {
    const { net, remaining } = buyerTotals(120, [buyers[0], { ...buyers[1], otherCosts }])
    const mixed = wholeLoadEstimate(net, remaining, [lucknow])
    assert.equal(takeHomeDifference(mixed.total, fullMandiNet), difference)
  }
})

test('the comparison uses displayed paise and handles losses in either plan', () => {
  assert.equal(takeHomeDifference(-100.01, -150.005), 50)
  assert.equal(takeHomeDifference(-150.01, -100.014), -50)
  assert.equal(takeHomeDifference(0, -0.004), 0)
  assert.equal(takeHomeDifference(0, 0.005), -0.01)
  assert.equal(takeHomeDifference(100, null), null)
  assert.equal(takeHomeDifference(NaN, 10), null)
})

test('full allocation uses just the buyer amount and an unallocated load uses its full-load quote', () => {
  assert.deepEqual(wholeLoadEstimate(190000, 0, [lucknow]), { best: undefined, mandiNet: 0, total: 190000 })
  assert.deepEqual(wholeLoadEstimate(190000, 0, []), { best: undefined, mandiNet: 0, total: 190000 })
  assert.deepEqual(wholeLoadEstimate(-10.01, 0, [lucknow]), { best: undefined, mandiNet: 0, total: -10.01 })
  assert.equal(wholeLoadEstimate(0, 30, [lucknow]).total, 20879.73)
})

test('unpriced remaining quantity stays unknown while break-even and loss-making sales count', () => {
  assert.equal(wholeLoadEstimate(130000, 30, []), null)
  assert.equal(wholeLoadEstimate(130000, 30, [{ ...lucknow, unusual_price: true }]), null)
  assert.equal(wholeLoadEstimate(130000, 30, [{ ...lucknow, net_total: 0 }]).total, 130000)
  const loss = { ...lucknow, net_total: -12.005 }
  assert.deepEqual(wholeLoadEstimate(100.01, 0.1, [loss]), { best: loss, mandiNet: -12.01, total: 88 })
})

test('mandi comparison sends only the saved unconfirmed quintals for the original plan', async t => {
  const { remaining } = buyerTotals(120, [{ name: 'Buyer A', quantity: 75, price: 1400, transport: 25 },
    { name: 'Buyer B', quantity: 42.5, price: 1500, otherCosts: 1.05 }])
  const signal = new AbortController().signal
  const result = { quantity_qtl: 2.5, options: [], full_load_mandi: null, compared: null, variety_found: null, today: '2026-12-09', names_hi: {} }
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    assert.equal(url, '/api/answer/plan%2F1/remaining-mandis')
    assert.equal(init.method, 'POST')
    assert.equal(init.signal, signal)
    assert.deepEqual(JSON.parse(init.body), { quantity_qtl: 2.5 })
    return Response.json(result)
  })
  assert.deepEqual(await getRemainingMandis('plan/1', remaining, signal), result)
})
