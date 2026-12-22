import test from 'node:test'
import assert from 'node:assert/strict'
import { resolveRoute, safeNext } from './guard.js'

test('손님 전용이 아닌 경로는 next를 붙여 로그인으로', () => {
  assert.deepEqual(resolveRoute({ fullPath: '/stocks/kr/005930?tab=news', meta: {} }, null),
    { path: '/login', query: { next: '/stocks/kr/005930?tab=news' } })
})

test('손님 전용 경로는 로그인 없이 통과', () => {
  assert.equal(resolveRoute({ fullPath: '/login', meta: { guestOnly: true } }, null), true)
})

test('로그인 사용자는 어느 경로든 통과하고 손님 전용에서는 주 화면으로', () => {
  assert.equal(resolveRoute({ fullPath: '/stocks', meta: {} }, { email: 'a@b.c' }), true)
  assert.deepEqual(resolveRoute({ fullPath: '/login', meta: { guestOnly: true } }, { email: 'a@b.c' }), { path: '/portfolio' })
})

test('safeNext는 같은 사이트 경로만 따른다', () => {
  assert.equal(safeNext('/stocks?x=1'), '/stocks?x=1')
  assert.equal(safeNext('//evil.com'), '/portfolio')
  assert.equal(safeNext('/' + String.fromCharCode(92) + 'evil.com'), '/portfolio')
  assert.equal(safeNext('https://evil.com'), '/portfolio')
  assert.equal(safeNext(undefined), '/portfolio')
})

// 종목 탭 통합(JMC-111)
import { clustersRedirect, dcaRedirect } from './guard.js'

test('옛 주소: 종목 묶음과 적립식 탭은 종목 탭으로 온다', () => {
  assert.deepEqual(clustersRedirect({ query: { c: 'g-52' } }), { path: '/stocks', query: { c: 'g-52' } })
  assert.deepEqual(clustersRedirect({ query: {} }), { path: '/stocks', query: {} })
  assert.deepEqual(dcaRedirect({ query: { tab: 'dca', market: 'us', symbol: 'BRK.B' } }), { path: '/stocks/us/BRK.B' })
  assert.equal(dcaRedirect({ query: { tab: 'sim' } }), true)
})

// 포트폴리오 탭 개편(JMC-112)
import { createMemoryHistory, createRouter } from 'vue-router'
import { PORTFOLIO_PATH } from './guard.js'

test('트리맵과 성과 보기는 같은 라우트라 토글해도 화면(저장하지 않은 편집)이 다시 만들어지지 않는다', () => {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: PORTFOLIO_PATH, name: 'portfolio', component: {} }] })
  const treemap = router.resolve('/portfolio')
  const perf = router.resolve('/portfolio/performance')
  assert.equal(treemap.name, 'portfolio')
  assert.equal(perf.name, 'portfolio')
  assert.ok(!treemap.params.view)
  assert.equal(perf.params.view, 'performance')
  assert.equal(router.resolve('/portfolio/x').matched.length, 0)
})
