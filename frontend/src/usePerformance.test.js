import test from 'node:test'
import assert from 'node:assert/strict'
import { nextTick, reactive, ref } from 'vue'
import { usePerformance } from './usePerformance.js'

const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)) }
const body = (value) => ({ as_of: '2026-12-21', series: [{ value_krw: 90 }, { value_krw: value }], benchmark: 'kodex200' })

function setup(reply) {
  const calls = []
  globalThis.document = { cookie: 'csrftoken=x' }
  globalThis.fetch = async (url) => {
    calls.push(String(url))
    const data = await reply(String(url))
    return new Response(JSON.stringify(data), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }
  const store = reactive({ currentId: 1, updatedAt: 'a', saved: [] })
  const active = ref(false)
  return { calls, store, active, p: usePerformance(store, active) }
}

test('성과는 보일 때만 받고, 토글로 다녀와도 다시 받지 않으며, 저장하면 다시 받는다', async () => {
  const { calls, store, active, p } = setup(async () => body(100))
  await settle()
  assert.equal(calls.length, 0)
  active.value = true
  await settle()
  assert.equal(calls.length, 1)
  assert.equal(p.lastValue, 100)
  active.value = false
  await nextTick()
  active.value = true
  await settle()
  assert.equal(calls.length, 1)
  store.updatedAt = 'b'
  await settle()
  assert.equal(calls.length, 2)
})

test('기간을 고른 채 포트폴리오를 바꾸면 전체 기간으로 한 번만 받는다', async () => {
  const { calls, store, active, p } = setup(async () => body(100))
  active.value = true
  await settle()
  p.months = 6
  await settle()
  assert.ok(calls.at(-1).includes('from=2026-06-21'))
  store.currentId = 2
  await settle()
  assert.equal(calls.length, 3)
  assert.ok(calls.at(-1).includes('portfolio=2') && !calls.at(-1).includes('from='))
  assert.equal(p.months, null)
})

test('앞 포트폴리오의 늦은 응답은 버린다', async () => {
  let release
  const slow = new Promise((r) => { release = r })
  const { store, active, p } = setup(async (url) => (url.includes('portfolio=1') ? slow : body(200)))
  active.value = true
  await settle()
  store.currentId = 2
  await settle()
  release(body(100))
  await settle()
  assert.equal(p.lastValue, 200)
})

test('받기에 실패했으면 토글로 다녀올 때 다시 받는다', async () => {
  let down = true
  const { calls, active, p } = setup(async () => { if (down) throw new TypeError('끊김'); return body(100) })
  active.value = true
  await settle()
  assert.ok(p.perfError)
  down = false
  active.value = false
  await nextTick()
  active.value = true
  await settle()
  assert.equal(calls.length, 2)
  assert.equal(p.perfError, null)
  assert.equal(p.lastValue, 100)
})

test('받기에 실패한 뒤 포트폴리오를 바꿔도 앞 포트폴리오의 기간과 값이 남지 않는다', async () => {
  let down = false
  const { calls, store, active, p } = setup(async () => { if (down) throw new TypeError('끊김'); return body(100) })
  active.value = true
  await settle()
  down = true
  p.months = 6
  await settle()
  assert.ok(p.perfError)
  active.value = false
  await nextTick()
  store.currentId = 2
  active.value = true
  await settle()
  assert.ok(calls.at(-1).includes('portfolio=2') && !calls.at(-1).includes('from='))
  assert.equal(p.months, null)
  assert.equal(p.perf, null)
})

test('평가액이 하루치뿐이면 기간을 고를 수 없고, 요약은 성과와 같은 조건으로 부른다', async () => {
  let days = 1
  const { calls, store, active, p } = setup(async () => ({ ...body(100), series: body(100).series.slice(-days) }))
  active.value = true
  await settle()
  assert.equal(p.lastAsOf, null)
  days = 2
  store.updatedAt = 'b'
  await settle()
  assert.equal(p.lastAsOf, '2026-12-21')
  p.months = 36
  await settle()
  assert.ok(calls.at(-1).endsWith(p.query) && p.query.includes('from=2023-12-21'))
})
