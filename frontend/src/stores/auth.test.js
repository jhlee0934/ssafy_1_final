import test from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { useAuthStore } from './auth.js'
import { usePortfolioStore } from './portfolio.js'
import { useFavoritesStore } from './favorites.js'

const json = (status, body) => ({ ok: status < 400, status, text: async () => JSON.stringify(body) })

function fresh(reply) {
  globalThis.document = { cookie: 'csrftoken=t' }
  globalThis.fetch = async () => reply()
  setActivePinia(createPinia())
  return { auth: useAuthStore(), portfolio: usePortfolioStore() }
}

test('계정이 바뀌면 앞 계정의 보유·평가를 비운다', async () => {
  let user = { email: 'a@x' }
  const { auth, portfolio } = fresh(() => json(200, user))
  await auth.login('a@x', 'pw')
  portfolio.currentId = 7
  portfolio.result = { assets: [{ market: 'kr', symbol: '005930', cluster_id: 'g-3' }], clusters: [] }
  user = null
  await auth.logout()
  assert.equal(portfolio.result, null)
  assert.equal(portfolio.currentId, null)
})

test('같은 계정을 다시 받으면 보유를 지우지 않는다', async () => {
  const { auth, portfolio } = fresh(() => json(200, { email: 'a@x' }))
  await auth.login('a@x', 'pw')
  portfolio.result = { assets: [], clusters: [] }
  await auth.fetchMe()
  assert.deepEqual(portfolio.result, { assets: [], clusters: [] })
})

test('로그인 전에 넣어 둔 종목은 로그인해도 남는다', async () => {
  // 종목 화면의 '포트폴리오에 넣어 보기'는 비로그인이면 로그인 화면을 거쳐 포트폴리오로 간다
  const { auth, portfolio } = fresh(() => json(200, { email: 'a@x' }))
  portfolio.queueAdd({ market: 'kr', symbol: '005930' })
  portfolio.currentId = 3
  await auth.login('a@x', 'pw')
  assert.deepEqual(portfolio.pending, [{ market: 'kr', symbol: '005930' }])
  assert.equal(portfolio.currentId, 3)
})

test('계정이 바뀌면 앞 계정의 즐겨찾기를 비우고 다시 받게 한다', async () => {
  let user = { email: 'a@x' }
  const { auth } = fresh(() => json(200, user))
  await auth.login('a@x', 'pw')
  const fav = useFavoritesStore()
  fav.keys = new Set(['kr:005930'])
  fav.loaded = true
  user = { email: 'b@x' }
  await auth.login('b@x', 'pw')
  assert.equal(fav.has('kr', '005930'), false)
  assert.equal(fav.loaded, false)
})
