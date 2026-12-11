import test from 'node:test'
import assert from 'node:assert/strict'
import { resolveTheme } from './theme.js'

test('resolveTheme: 저장한 선택이 먼저, 없으면 시스템 설정', () => {
  assert.equal(resolveTheme('dark', false), 'dark')
  assert.equal(resolveTheme('light', true), 'light')
  assert.equal(resolveTheme(null, true), 'dark')
  assert.equal(resolveTheme(null, false), 'light')
  assert.equal(resolveTheme('blue', true), 'dark')
})
