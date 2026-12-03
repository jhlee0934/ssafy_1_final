import test from 'node:test'
import assert from 'node:assert/strict'
import { resolveRoute } from './guard.js'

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
