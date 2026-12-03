import test from 'node:test'
import assert from 'node:assert/strict'
import { ApiError, api } from './api.js'

function setup({ cookie = '', fetchImpl }) {
  globalThis.document = { cookie }
  const calls = []
  globalThis.fetch = async (url, opts = {}) => {
    calls.push({ url, opts })
    return fetchImpl(url, opts)
  }
  return calls
}

const json = (status, body) => ({ ok: status < 400, status, text: async () => JSON.stringify(body) })
const empty = (status) => ({ ok: false, status, text: async () => '' })

test('CSRF 쿠키를 받으러 가다 연결이 끊기면 ApiError(0)', async () => {
  setup({ fetchImpl: async () => { throw new TypeError('Failed to fetch') } })
  await assert.rejects(api('/x', { method: 'POST', body: {} }), (e) => e instanceof ApiError && e.status === 0)
})

test('CSRF 토큰이 없으면 헤더를 보내지 않는다', async () => {
  const calls = setup({ fetchImpl: async () => json(200, {}) })
  await api('/x', { method: 'POST', body: {} })
  assert.ok(!('X-CSRFToken' in calls.at(-1).opts.headers))
})

test('토큰이 있으면 X-CSRFToken을 붙인다', async () => {
  const calls = setup({ cookie: 'csrftoken=abc', fetchImpl: async () => json(200, {}) })
  await api('/x', { method: 'POST', body: {} })
  assert.equal(calls.at(-1).opts.headers['X-CSRFToken'], 'abc')
})

test('개발 프록시가 backend에 못 붙어 본문 없는 5xx를 주면 ApiError(0)', async () => {
  setup({ fetchImpl: async () => empty(500) })
  await assert.rejects(api('/health'), (e) => e.status === 0)
})

test('backend가 JSON으로 준 503은 그대로 둔다', async () => {
  setup({ fetchImpl: async () => json(503, { detail: '점검 중' }) })
  await assert.rejects(api('/health'), (e) => e.status === 503 && e.detail === '점검 중')
})

test('Django가 HTML 오류 페이지로 준 500은 서버 오류로 남긴다', async () => {
  setup({ fetchImpl: async () => ({ ok: false, status: 500, text: async () => '<html>Server Error</html>' }) })
  await assert.rejects(api('/x'), (e) => e.status === 500)
})
