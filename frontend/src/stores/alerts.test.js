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

test('markRead는 PATCH 응답 한 건으로 바꿔 끼워 읽지 않은 개수를 줄인다', async () => {
  const store = fresh(json(404, {}))
  store.items = [disclosure(1), disclosure(2)]
  const calls = []
  globalThis.fetch = async (url, opts) => { calls.push([url, opts.method]); return json(200, disclosure(1, '2026-12-10T01:00:00Z')) }
  await store.markRead(1)
  assert.deepEqual(calls, [['/api/alerts/1', 'PATCH']])
  assert.equal(store.unread, 1)
})

test('markRead는 이미 읽은 건에 요청을 보내지 않고, 실패하면 목록을 그대로 두며 던지지 않는다', async () => {
  const store = fresh(json(404, {}))
  store.items = [disclosure(1), disclosure(2, '2026-12-09T02:00:00Z')]
  let calls = 0
  globalThis.fetch = async () => { calls++; return json(502, {}) }
  await store.markRead(2)
  assert.equal(calls, 0)
  await store.markRead(1)
  assert.equal(store.unread, 1)
})

test('markRead 응답이 오기 전에 로그아웃하면 응답을 버린다', async () => {
  const store = fresh(json(404, {}))
  store.items = [disclosure(1)]
  let release
  globalThis.fetch = () => new Promise((r) => { release = () => r(json(200, disclosure(1, '2026-12-10T01:00:00Z'))) })
  const pending = store.markRead(1)
  // api()는 CSRF 확인 뒤에 fetch를 부르므로 요청이 나갈 때까지 기다린다
  while (!release) await new Promise((r) => setTimeout(r, 0))
  store.stop()
  store.items = [disclosure(1)] // 다음 사용자의 같은 id
  release()
  await pending
  assert.equal(store.unread, 1)
})

test('markAllRead는 읽지 않은 건만 PATCH한다', async () => {
  const store = fresh(json(404, {}))
  store.items = [disclosure(1), disclosure(2, '2026-12-09T02:00:00Z'), disclosure(3)]
  const ids = []
  globalThis.fetch = async (url) => { const id = Number(url.split('/').at(-1)); ids.push(id); return json(200, disclosure(id, '2026-12-10T01:00:00Z')) }
  await store.markAllRead()
  assert.deepEqual(ids.sort(), [1, 3])
  assert.equal(store.unread, 0)
})

test('loaded는 내역을 받았거나 알림 API가 없을 때(404) 켜지고, 그 밖의 실패에는 꺼진 채 다시 받는다', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const ok = fresh(json(200, [disclosure(1)]))
  assert.equal(ok.loaded, false)
  await ok.start()
  assert.equal(ok.loaded, true)
  assert.equal(ok.failed, false)
  ok.stop()
  assert.equal(ok.loaded, false)

  const none = fresh(json(404, {}))
  await none.start()
  assert.equal(none.loaded, true)

  const down = fresh(json(502, {}))
  await down.start()
  assert.equal(down.loaded, false)
  assert.equal(down.failed, true)
})
