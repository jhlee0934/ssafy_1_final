import test from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { usePortfolioStore } from './portfolio.js'

const json = (status, body) => ({ ok: status < 400, status, text: async () => JSON.stringify(body) })
const stock = (symbol, quantity) => ({ market: 'kr', symbol, name: symbol, currency: 'KRW', is_etf: false, asset_class: 'equity', quantity })

function fresh(fetchImpl) {
  globalThis.document = { cookie: 'csrftoken=t' }
  globalThis.fetch = fetchImpl
  setActivePinia(createPinia())
  return usePortfolioStore()
}

test('행 오류로 계산이 실패하면 이전 결과를 지운다(표와 다른 숫자를 보이지 않는다)', async () => {
  let reply = json(200, { assets: [], warnings: [] })
  const store = fresh(async () => reply)
  store.add(stock('005930', '10'))
  await store.evaluateNow()
  assert.ok(store.result)
  store.add(stock('000660', '1'))
  reply = json(400, { detail: 'x', fields: { holdings: [{}, { symbol: ['시세가 없습니다.'] }] } })
  await store.evaluateNow()
  assert.equal(store.result, null)
  assert.deepEqual(store.rowErrors['kr:000660'].symbol, ['시세가 없습니다.'])
})

test('저장 중에 행을 지워도 저장 오류는 보낸 행에 붙는다', async () => {
  let release
  const store = fresh(() => new Promise((r) => { release = r }))
  for (const s of ['000001', '000002', '000003']) store.add(stock(s, '1'))
  const saving = store.save()
  await new Promise((r) => setTimeout(r, 0))
  store.remove('kr:000001')
  release(json(400, { detail: 'x', fields: { holdings: [{}, {}, { symbol: ['없는 종목입니다.'] }] } }))
  await saving
  assert.deepEqual(Object.keys(store.rowErrors), ['kr:000003'])
})

test('저장 응답을 기다리는 동안 고친 입력은 응답에 덮이지 않는다', async () => {
  let release
  let calls = 0
  const store = fresh(() => (++calls === 1 ? new Promise((r) => { release = r }) : Promise.resolve(json(200, { assets: [], warnings: [] }))))
  store.add(stock('000001', '10'))
  const saving = store.save()
  await new Promise((r) => setTimeout(r, 0))
  store.update('kr:000001', { quantity: '20' })
  release(json(200, { holdings: [stock('000001', '10')], evaluation: { assets: [], warnings: [] }, updated_at: '2026-12-03T00:00:00Z' }))
  await saving
  assert.equal(store.rows[0].quantity, '20')
  assert.equal(store.saved[0].quantity, '10')
  assert.equal(store.dirty, true)
})

test('새로 만든 스토어의 디바운스 재계산은 그 스토어의 행을 보낸다', async () => {
  const first = fresh(async () => json(200, { assets: [], warnings: [] }))
  first.add(stock('000001', '1'))
  const bodies = []
  const second = fresh(async (url, init) => { bodies.push(init.body); return json(200, { assets: [], warnings: [] }) })
  second.add(stock('000002', '1'))
  await new Promise((r) => setTimeout(r, 600))
  assert.equal(bodies.length, 1)
  assert.match(bodies[0], /000002/)
})

test('넣어 보기로 담은 종목은 주 화면을 열어 불러온 뒤에도 남는다', async () => {
  const store = fresh(async () => json(200, { holdings: [stock('005930', '1')], evaluation: { assets: [], warnings: [] }, updated_at: 'x' }))
  store.queueAdd(stock('000660', ''))
  store.queueAdd(stock('005930', ''))
  await store.load()
  assert.deepEqual(store.rows.map((r) => r.key), ['kr:005930', 'kr:000660'])
  assert.deepEqual(store.pending, [])
  assert.equal(store.dirty, true)
})
