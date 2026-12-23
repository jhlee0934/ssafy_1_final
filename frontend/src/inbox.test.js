import test from 'node:test'
import assert from 'node:assert/strict'
import { ALERT_TABS, alertTarget, inTab, stripAlerts, switchesInPlace } from './inbox.js'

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
  // 다른 화면에서는 주 화면이 새로 뜨면서 받는다(성과 보기는 주 화면과 같은 경로 이름이다)
  assert.equal(switchesInPlace('stocks', 2, 1), false)
})

test('알림 띠: 이 포트폴리오의 점검·변화·심리 알림만, 읽지 않은 가장 새 것이 위', () => {
  const n = (id, type, pid, read) => ({ id, type, payload: { portfolio_id: pid }, read_at: read ? 'x' : null })
  const items = [n(9, 'surge', 1), n(8, 'urgent', 2), n(7, 'checkup', 1, true), n(6, 'urgent', 1), n(5, 'sentiment', 1)]
  const s = stripAlerts(items, 1)
  assert.equal(s.top.id, 6)
  assert.deepEqual(s.older.map((x) => x.id), [7, 5])
  // 방금 누른 알림은 읽음이 되어도 위에 남는다
  assert.equal(stripAlerts(items, 1, 7).top.id, 7)
  // 다른 포트폴리오의 알림 id면 무시한다
  assert.equal(stripAlerts(items, 1, 8).top.id, 6)
  const read = stripAlerts([n(7, 'checkup', 1, true)], 1)
  assert.equal(read.top, null)
  assert.equal(read.older.length, 1)
  assert.deepEqual(stripAlerts(items, null), { top: null, older: [] })
  assert.deepEqual(stripAlerts([{ id: 1, type: 'urgent', payload: null, read_at: null }], 1), { top: null, older: [] })
})
