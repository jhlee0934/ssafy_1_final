import test from 'node:test'
import assert from 'node:assert/strict'
import { tweenAt } from './tween.js'

test('tweenAt: 앞 값에서 시작해 정확히 새 값에서 끝나고 넘치지 않는다', () => {
  assert.equal(tweenAt(100, 200, 0), 100)
  assert.equal(tweenAt(0.1, 0.3, 1), 0.3)
  assert.equal(tweenAt(100, 200, 1.4), 200)
  const mid = tweenAt(200, 100, 0.5)
  assert.ok(mid < 200 && mid > 100)
})
