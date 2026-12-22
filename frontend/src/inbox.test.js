import test from 'node:test'
import assert from 'node:assert/strict'
import { ALERT_TABS, alertTarget, inTab, switchesInPlace } from './inbox.js'

const a = (type, payload) => ({ id: 1, type, payload, created_at: '2026-12-10T00:00:00Z', read_at: null })

test('탭 묶음', () => {
  assert.deepEqual(ALERT_TABS.map((t) => t.key), ['all', 'check', 'price', 'disclosure'])
  assert.ok(inTab(a('urgent', {}), 'check'))
  assert.ok(inTab(a('stoploss', {}), 'price'))
  assert.ok(!inTab(a('surge', {}), 'disclosure'))
  assert.ok(inTab(a('whatever', {}), 'all'))
})

test('포트폴리오 알림은 portfolio_id로, 거래정지 urgent도 포트폴리오로', () => {
  assert.deepEqual(alertTarget(a('checkup', { portfolio_id: 7 })), { kind: 'portfolio', id: 7 })
  assert.deepEqual(alertTarget(a('urgent', { reason: 'suspended', market: 'kr', symbol: '005930', portfolio_id: 3 })), { kind: 'portfolio', id: 3 })
  assert.deepEqual(alertTarget(a('sentiment', { portfolio_id: 2 })), { kind: 'portfolio', id: 2 })
})

test('가격 알림은 종목 대시보드, 공시는 원문(없으면 대시보드)', () => {
  assert.deepEqual(alertTarget(a('surge', { market: 'us', symbol: 'AAPL' })), { kind: 'stock', path: '/stocks/us/AAPL' })
  assert.deepEqual(alertTarget(a('disclosure', { market: 'kr', symbol: '005930', url: 'https://dart.fss.or.kr/x' })),
    { kind: 'url', url: 'https://dart.fss.or.kr/x', path: '/stocks/kr/005930' })
  assert.deepEqual(alertTarget(a('disclosure', { market: 'kr', symbol: '005930' })), { kind: 'stock', path: '/stocks/kr/005930' })
})

test('필드가 빠지면 null', () => {
  assert.equal(alertTarget(a('checkup', {})), null)
  assert.equal(alertTarget(a('surge', { market: 'kr' })), null)
  assert.equal(alertTarget(a('disclosure', {})), null)
  assert.equal(alertTarget(a('mystery', { portfolio_id: 1 })), null)
  assert.equal(alertTarget({ id: 1, type: 'surge', payload: null }), null)
})

test('주 화면이 다른 포트폴리오를 보이는 중이면 그 자리에서 다시 받는다', () => {
  assert.equal(switchesInPlace('portfolio', 2, 1), true)
  // 같은 포트폴리오면 표가 이미 맞다
  assert.equal(switchesInPlace('portfolio', 1, 1), false)
  // 다른 화면에서는 주 화면이 새로 뜨면서 받는다(성과 화면도 경로 이름이 다르다)
  assert.equal(switchesInPlace('stocks', 2, 1), false)
  assert.equal(switchesInPlace('performance', 2, 1), false)
})
