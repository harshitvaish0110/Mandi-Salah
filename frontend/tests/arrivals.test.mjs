import assert from 'node:assert/strict'
import test from 'node:test'
import { menuRows, sortedChoices } from '../src/lib/marketPlan.ts'

test('arrival evidence follows its mandi through sorting and is never applied to a purchase centre', () => {
  const arrivals = { typical_qtl: 25.75, days: 4, first_date: '2026-12-01', last_date: '2026-12-07',
    source: 'UP Agmarknet', reported_product: { en: 'White potato', hi: 'सफेद आलू' }, above_typical: true }
  const facts = { qty_qtl: 40, options: [
    { market: 'Near', modal_price: 1100, arrivals: null },
    { market: 'Far', modal_price: 1350, arrivals },
    { market: 'Old', modal_price: 900 },
  ], msp_centre: { msp: 1200, centre: { name: 'Centre' } } }
  const rows = sortedChoices(menuRows({}, { facts }), 'price', 'en')
  assert.deepEqual(rows.map(r => [r.market, r.arrivals]), [
    ['Far', arrivals], ['Centre', undefined], ['Near', null], ['Old', undefined],
  ])
})
