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
