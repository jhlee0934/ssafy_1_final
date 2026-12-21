import test from 'node:test'
import assert from 'node:assert/strict'
import { loginLink, resolveRoute, safeNext } from './guard.js'

test('보호 경로는 next를 붙여 로그인으로', () => {
  assert.deepEqual(resolveRoute({ fullPath: '/portfolio?x=1', meta: { requiresAuth: true } }, null),
    { path: '/login', query: { next: '/portfolio?x=1' } })
})

test('로그인 사용자는 guestOnly에서 주 화면으로', () => {
  assert.deepEqual(resolveRoute({ fullPath: '/', meta: { guestOnly: true } }, { email: 'a@b.c' }), { path: '/portfolio' })
})

test('공개 경로는 통과', () => {
  assert.equal(resolveRoute({ fullPath: '/stocks', meta: {} }, null), true)
})

test('safeNext는 같은 사이트 경로만 따른다', () => {
  assert.equal(safeNext('/stocks?x=1'), '/stocks?x=1')
  assert.equal(safeNext('//evil.com'), '/portfolio')
  assert.equal(safeNext('/' + String.fromCharCode(92) + 'evil.com'), '/portfolio')
  assert.equal(safeNext('https://evil.com'), '/portfolio')
  assert.equal(safeNext(undefined), '/portfolio')
})

test('머리말 로그인 링크는 보던 화면을 next로 넘긴다', () => {
  assert.deepEqual(loginLink('/stocks/kr/005930?tab=news'), { path: '/login', query: { next: '/stocks/kr/005930?tab=news' } })
  assert.deepEqual(loginLink('/'), { path: '/login' })
  assert.deepEqual(loginLink('/login?next=/feed'), { path: '/login' })
})
