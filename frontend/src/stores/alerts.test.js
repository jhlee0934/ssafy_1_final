import test from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { useAlertsStore } from './alerts.js'

const json = (status, body) => ({ ok: status < 400, status, text: async () => JSON.stringify(body) })
const sockets = []
class FakeSocket {
  constructor(url) { this.url = url; sockets.push(this) }
  close() { this.onclose?.() }
}

function fresh(reply) {
  sockets.length = 0
  globalThis.document = { cookie: 'csrftoken=t' }
  globalThis.location = { protocol: 'http:', host: 'localhost:5173' }
  globalThis.WebSocket = FakeSocket
  globalThis.fetch = async () => reply
  setActivePinia(createPinia())
  return useAlertsStore()
}

const disclosure = (id, read_at = null) => ({ id, type: 'disclosure', payload: { name: '삼성전자', title: '주요사항보고서' }, created_at: '2026-12-09T01:00:00Z', read_at })

test('내역을 받아 읽지 않은 개수를 세고 소켓을 연다', async () => {
  const store = fresh(json(200, [disclosure(1), disclosure(2, '2026-12-09T02:00:00Z')]))
  await store.start()
  assert.equal(store.unread, 1)
  assert.equal(sockets.length, 1)
  assert.equal(sockets[0].url, 'ws://localhost:5173/ws/alerts/')
})

test('알림 API가 없으면(404) 빈 목록으로 두고 소켓을 열지 않는다', async () => {
  const store = fresh(json(404, { detail: '없음' }))
  await store.start()
  assert.deepEqual(store.items, [])
  assert.equal(sockets.length, 0)
})

test('처음 받기가 404가 아닌 이유로 실패하면 늦춰 다시 받고, 붙으면 소켓을 연다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const store = fresh(json(502, { detail: 'x' }))
  await store.start()
  assert.equal(sockets.length, 0)
  globalThis.fetch = async () => json(200, [disclosure(1)])
  t.mock.timers.tick(1000)
  await new Promise((r) => setImmediate(r))
  assert.deepEqual(store.items.map((x) => x.id), [1])
  assert.equal(sockets.length, 1)
})

test('붙자마자 끊는 서버에는 재연결 대기가 점점 늘고, 오래 붙어 있었으면 처음으로 돌아간다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const store = fresh(json(200, []))
  await store.start()
  sockets[0].onopen()
  sockets[0].onclose()
  t.mock.timers.tick(1000)
  sockets[1].onopen()
  sockets[1].onclose()
  t.mock.timers.tick(1999)
  assert.equal(sockets.length, 2)
  t.mock.timers.tick(1)
  assert.equal(sockets.length, 3)
  sockets[2].onopen()
  t.mock.timers.tick(5000)
  sockets[2].onclose()
  t.mock.timers.tick(1000)
  assert.equal(sockets.length, 4)
})

test('새 알림은 맨 앞에 넣고 토스트를 띄우며, 같은 id는 한 번만 받는다', async () => {
  const store = fresh(json(200, [disclosure(1)]))
  await store.start()
  sockets[0].onmessage({ data: JSON.stringify(disclosure(3)) })
  sockets[0].onmessage({ data: JSON.stringify(disclosure(3)) })
  assert.deepEqual(store.items.map((a) => a.id), [3, 1])
  assert.equal(store.toasts.length, 1)
  assert.equal(store.toasts[0].title, '새 공시')
  assert.equal(store.toasts[0].text, '삼성전자 · 주요사항보고서')
  store.dismiss(3)
  assert.equal(store.toasts.length, 0)
})

test('로그아웃하면 소켓을 닫고 다시 붙지 않으며 목록을 비운다', async () => {
  const store = fresh(json(200, [disclosure(1)]))
  await store.start()
  store.stop()
  assert.equal(store.socket, null)
  assert.deepEqual(store.items, [])
  assert.equal(sockets.length, 1)
})

test('내역을 받는 중에 로그아웃하면 늦게 온 응답을 버리고 소켓을 열지 않는다', async () => {
  let release
  const store = fresh(null)
  globalThis.fetch = () => new Promise((r) => { release = r })
  const starting = store.start()
  store.stop()
  release(json(200, [disclosure(1)]))
  await starting
  assert.deepEqual(store.items, [])
  assert.equal(sockets.length, 0)
})

test('앞 사용자의 늦은 응답이 다음 사용자 내역을 덮지 않고 소켓은 하나만 연다', async () => {
  const releases = []
  const store = fresh(null)
  globalThis.fetch = () => new Promise((r) => releases.push(r))
  const a = store.start()
  store.stop()
  const b = store.start()
  releases[1](json(200, [disclosure(2)]))
  await b
  releases[0](json(200, [disclosure(1)]))
  await a
  assert.deepEqual(store.items.map((x) => x.id), [2])
  assert.equal(sockets.length, 1)
})

test('끊기면 다시 붙고, 다시 붙으면 내역을 새로 받으며, 로그아웃 뒤에는 다시 붙지 않는다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let list = [disclosure(1)]
  const store = fresh(null)
  globalThis.fetch = async () => json(200, list)
  await store.start()
  sockets[0].onclose()
  t.mock.timers.tick(1000)
  assert.equal(sockets.length, 2)
  list = [disclosure(5), disclosure(1)]
  sockets[1].onopen()
  await new Promise((r) => setImmediate(r))
  assert.deepEqual(store.items.map((x) => x.id), [5, 1])
  sockets[1].onclose()
  store.stop()
  t.mock.timers.tick(30000)
  assert.equal(sockets.length, 2)
})

test('모양이 깨진 소켓 메시지는 버린다', async () => {
  const store = fresh(json(200, []))
  await store.start()
  sockets[0].onmessage({ data: '{깨짐' })
  assert.deepEqual(store.items, [])
})

test('다시 받기가 실패하면 가진 목록을 지우지 않는다', async () => {
  const store = fresh(json(200, [disclosure(1)]))
  await store.start()
  globalThis.fetch = async () => json(502, { detail: 'x' })
  sockets[0].onopen()
  await new Promise((r) => setImmediate(r))
  assert.deepEqual(store.items.map((x) => x.id), [1])
})

test('다시 받는 사이 소켓으로 온 알림은 응답에 없어도 남고, 같은 id는 서버 행을 쓴다', async () => {
  const store = fresh(json(200, [disclosure(1)]))
  await store.start()
  let release
  globalThis.fetch = () => new Promise((r) => { release = r })
  sockets[0].onopen()
  sockets[0].onmessage({ data: JSON.stringify({ ...disclosure(9), created_at: '2026-12-09T03:00:00Z' }) })
  release(json(200, [disclosure(1, '2026-12-09T02:00:00Z')]))
  await new Promise((r) => setImmediate(r))
  assert.deepEqual(store.items.map((x) => x.id), [9, 1])
  assert.equal(store.unread, 1)
})
