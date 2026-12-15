import test from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { useFavoritesStore } from './favorites.js'

const json = (status, body) => ({ ok: status < 400, status, text: async () => JSON.stringify(body) })

function fresh(replies) {
  globalThis.document = { cookie: 'csrftoken=t' }
  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push(init?.method ?? 'GET')
    return replies.shift()
  }
  setActivePinia(createPinia())
  return { store: useFavoritesStore(), calls }
}

test('별을 누르면 응답 전에 먼저 바뀌고, 서버 목록으로 맞춘다', async () => {
  const { store, calls } = fresh([json(200, []), json(201, [{ market: 'kr', symbol: '005930', name: '삼성전자' }])])
  await store.load()
  const pending = store.toggle('kr', '005930')
  assert.equal(store.has('kr', '005930'), true)
  await pending
  assert.equal(store.has('kr', '005930'), true)
  assert.deepEqual(calls, ['GET', 'POST'])
})

test('실패하면 되돌리고 서버 문장을 보여 준다', async () => {
  const { store } = fresh([json(200, []), json(400, { detail: '즐겨찾기는 100개까지 담을 수 있습니다.' })])
  await store.load()
  await store.toggle('kr', '005930')
  assert.equal(store.has('kr', '005930'), false)
  assert.equal(store.error, '즐겨찾기는 100개까지 담을 수 있습니다.')
})

test('응답 전에 같은 별을 또 누르면 무시한다', async () => {
  const { store, calls } = fresh([json(200, [{ market: 'kr', symbol: '005930' }]), json(200, [])])
  await store.load()
  const first = store.toggle('kr', '005930')
  await store.toggle('kr', '005930')
  await first
  assert.equal(store.has('kr', '005930'), false)
  assert.deepEqual(calls, ['GET', 'DELETE'])
})

// 응답 순서를 테스트가 정하도록 fetch를 붙잡아 둔다
function held() {
  globalThis.document = { cookie: 'csrftoken=t' }
  const waiting = []
  globalThis.fetch = (url, init) => new Promise((resolve) => waiting.push({ method: init?.method ?? 'GET', body: init?.body, resolve }))
  setActivePinia(createPinia())
  return { store: useFavoritesStore(), waiting }
}
const flush = () => new Promise((r) => setTimeout(r, 0))

test('다른 별 두 개를 잇달아 누르면 먼저 누른 별이 실패해도 뒤에 누른 별은 남는다', async () => {
  const { store, waiting } = held()
  store.loaded = true
  const a = store.toggle('kr', 'A')
  const b = store.toggle('kr', 'B')
  await flush()
  waiting[1].resolve(json(201, [{ market: 'kr', symbol: 'B' }]))
  await b
  waiting[0].resolve(json(400, { detail: '즐겨찾기는 100개까지 담을 수 있습니다.' }))
  await a
  assert.equal(store.has('kr', 'A'), false)
  assert.equal(store.has('kr', 'B'), true)
})

test('먼저 보낸 요청의 응답이 늦게 와도 뒤에 누른 별을 지우지 않는다', async () => {
  const { store, waiting } = held()
  store.loaded = true
  const a = store.toggle('kr', 'A')
  const b = store.toggle('kr', 'B')
  await flush()
  waiting[0].resolve(json(201, [{ market: 'kr', symbol: 'A' }]))
  await a
  assert.equal(store.has('kr', 'B'), true)
  waiting[1].resolve(json(201, [{ market: 'kr', symbol: 'A' }, { market: 'kr', symbol: 'B' }]))
  await b
  assert.deepEqual([store.has('kr', 'A'), store.has('kr', 'B')], [true, true])
})

test('목록을 받는 중에 여러 번 불러도 요청은 한 번이고, 그사이 누른 별을 덮지 않는다', async () => {
  const { store, waiting } = held()
  const l1 = store.load()
  const l2 = store.load()
  const t = store.toggle('kr', 'A')
  await flush()
  assert.deepEqual(waiting.map((w) => w.method), ['GET', 'POST'])
  waiting[0].resolve(json(200, []))
  await Promise.all([l1, l2])
  assert.equal(store.has('kr', 'A'), true)
  waiting[1].resolve(json(201, [{ market: 'kr', symbol: 'A' }]))
  await t
  assert.equal(store.has('kr', 'A'), true)
})
