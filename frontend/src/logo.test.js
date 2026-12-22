import test from 'node:test'
import assert from 'node:assert/strict'
import { logoBox, logoUrl } from './logo.js'

test('logoUrl: 우선주 심볼의 $를 주소에 맞게 바꾼다', () => {
  assert.equal(logoUrl('us', 'BRK.B'), '/api/logos/us/BRK.B')
  assert.equal(logoUrl('us', 'BAC$E'), '/api/logos/us/BAC%24E')
})

test('logoBox: 칸 가운데에 두되 글자 줄과 겹치지 않고, 작은 칸에는 두지 않는다', () => {
  assert.deepEqual(logoBox(400, 300, 48), { x: 172, y: 122, size: 56 })
  // 낮은 칸은 가운데가 글자와 겹쳐 글자 아래로 내린다
  const low = logoBox(200, 90, 48)
  assert.equal(low.y, 48)
  assert.ok(low.y + low.size <= 90)
  assert.equal(logoBox(200, 60, 48), null)
  // 글자가 없는 좁은 칸
  assert.deepEqual(logoBox(40, 40), { x: 10, y: 10, size: 20 })
  assert.equal(logoBox(20, 200), null)
})
