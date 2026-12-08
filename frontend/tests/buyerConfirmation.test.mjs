import assert from 'node:assert/strict'
import test from 'node:test'
import { agreementPaise, buyerKey, buyerTotals, readConfirmations, saveConfirmations } from '../src/lib/buyerConfirmation.ts'

const ravi = { id: 1, name: 'Ravi', quantity: 75, price: 1400, transport: 0, otherCosts: 0 }
const sita = { id: 2, name: 'Sita', quantity: 30, price: 1500, transport: 0, otherCosts: 0 }

function storage(t) {
  const data = new Map()
  const prior = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    getItem: key => data.get(key) ?? null, setItem: (k, v) => data.set(k, v), removeItem: k => data.delete(k),
  } })
  t.after(() => {
    if (prior) Object.defineProperty(globalThis, 'localStorage', prior)
    else delete globalThis.localStorage
  })
  return data
}

test('each buyer contributes their own quantity and rate to the total', () => {
  assert.deepEqual(buyerTotals(120, []), { remaining: 120, gross: 0, costs: 0, net: 0 })
  assert.deepEqual(buyerTotals(120, [ravi, sita]), { remaining: 15, gross: 150000, costs: 0, net: 150000 })
  assert.deepEqual(buyerTotals(120, [{ ...ravi, quantity: 90 }, sita]), { remaining: 0, gross: 171000, costs: 0, net: 171000 })
  assert.equal(buyerTotals(120, [{ ...ravi, quantity: 90.01 }, sita]), null)
  assert.deepEqual(buyerTotals(120, [sita]), { remaining: 90, gross: 45000, costs: 0, net: 45000 })
})

test('fractional weights can fill the load exactly and buyer amounts sum to the displayed total', () => {
  const small = { quantity: 0.1, price: 80.25 }
  assert.equal(agreementPaise(small), 803)
  assert.deepEqual(buyerTotals(0.3, [small, small, small]), { remaining: 0, gross: 24.09, costs: 0, net: 24.09 })
  assert.equal(buyerTotals(0.3, [small, small, small, { quantity: 1e-8, price: 8 }]), null)
  assert.deepEqual(buyerTotals(1e-6, [{ quantity: 3e-7, price: 1000 }]), { remaining: 7e-7, gross: 0, costs: 0, net: 0 })
})

test('each agreement deducts its expenses once, to the paisa, even when the sale makes a loss', () => {
  const first = { quantity: 0.1, price: 80.25, transport: 10.19 }
  const second = { quantity: 3, price: 2.35, otherCosts: 4.9 }
  assert.deepEqual(buyerTotals(4, [first]), { remaining: 3.9, gross: 8.03, costs: 10.19, net: -2.16 })
  assert.deepEqual(buyerTotals(4, [first, second]), { remaining: 0.9, gross: 15.08, costs: 15.09, net: -0.01 })
})

test('costs must be nonnegative rupee amounts in whole paise within the supported range', () => {
  for (const field of ['transport', 'otherCosts']) {
    for (const value of [-1, NaN, Infinity, 2.345, null, '15', Number.MAX_VALUE]) {
      assert.equal(buyerTotals(120, [{ ...ravi, [field]: value }]), null)
    }
  }
  const highCost = { ...sita, transport: 5e13 }
  assert.equal(buyerTotals(120, [{ ...highCost, otherCosts: 5e13 }]), null)
  assert.equal(buyerTotals(120, [highCost, highCost]), null)
})

test('invalid prices, quantities and excessive totals cannot become a confirmed agreement', () => {
  for (const quantity of [0, -1, 121, NaN, Infinity]) {
    assert.equal(buyerTotals(120, [{ quantity, price: 1 }]), null)
  }
  for (const price of [0, -1, NaN, Infinity, 0.001, 2.345, Number.MAX_VALUE]) {
    assert.equal(buyerTotals(120, [{ quantity: 1, price }]), null)
  }
})

test('a single saved agreement survives adding, editing and removing buyers and reloading', async t => {
  const data = storage(t)
  data.set(buyerKey('a'), JSON.stringify({ quantity: 75, price: 1400 }))
  const [legacy] = readConfirmations('a', 120)
  assert.deepEqual(legacy, { ...ravi, name: '' })
  await saveConfirmations('a', 120, [legacy], [legacy, sita])
  assert.deepEqual(readConfirmations('a', 120), [legacy, sita])
  assert.deepEqual(readConfirmations('b', 120), [])
  await assert.rejects(saveConfirmations('a', 120, [legacy, sita], [legacy, { ...sita, quantity: 46 }]))
  assert.deepEqual(readConfirmations('a', 120), [legacy, sita])
  const edited = { ...legacy, name: 'Ravi', quantity: 80, price: 1350 }
  await saveConfirmations('a', 120, [legacy, sita], [edited, sita])
  assert.deepEqual(buyerTotals(120, readConfirmations('a', 120)), { remaining: 10, gross: 153000, costs: 0, net: 153000 })
  await saveConfirmations('a', 120, [edited, sita], [edited])
  await saveConfirmations('a', 120, [edited], [])
  assert.equal(data.has(buyerKey('a')), false)
})

test('previous multi-buyer plans retain their terms and detect competing cost-only edits', async t => {
  const data = storage(t)
  data.set(buyerKey('a'), JSON.stringify([ravi, sita].map(({ id, name, quantity, price }) => ({ id, name, quantity, price }))))
  const previous = readConfirmations('a', 120)
  assert.deepEqual(previous, [ravi, sita])
  const updated = [{ ...ravi, transport: 25.25, otherCosts: 1.05 }, sita]
  await saveConfirmations('a', 120, previous, updated)
  assert.deepEqual(readConfirmations('a', 120), updated)
  assert.deepEqual(await saveConfirmations('a', 120, previous, [ravi]), { buyers: updated, changed: true })
  await assert.rejects(saveConfirmations('a', 120, updated, [{ ...ravi, otherCosts: -1 }, sita]))
  assert.deepEqual(readConfirmations('a', 120), updated)
})

test('a stale tab cannot replace agreements added by another tab', async t => {
  storage(t)
  await saveConfirmations('a', 120, [], [ravi])
  assert.deepEqual(await saveConfirmations('a', 120, [], [sita]), { buyers: [ravi], changed: true })
  assert.deepEqual(readConfirmations('a', 120), [ravi])
})

test('simultaneous saves cannot claim the same unallocated load twice', async t => {
  storage(t)
  const results = await Promise.all([
    saveConfirmations('a', 120, [], [ravi]),
    saveConfirmations('a', 120, [], [sita]),
  ])
  assert.equal(results.filter(result => !result.changed).length, 1)
  assert.deepEqual(readConfirmations('a', 120), results.find(result => !result.changed).buyers)
})

test('damaged or incompatible stored records do not produce a false confirmed balance', async t => {
  const data = storage(t)
  for (const raw of ['{', '{"quantity":"25","price":90}', 'null', JSON.stringify([ravi, ravi]), JSON.stringify([ravi, sita])]) {
    data.set(buyerKey('a'), raw)
    assert.deepEqual(readConfirmations('a', 100), [])
  }
  await saveConfirmations('a', 100, [], [sita])
  assert.deepEqual(readConfirmations('a', 100), [sita])
})
