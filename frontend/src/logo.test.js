import test from 'node:test'
import assert from 'node:assert/strict'
import { cutLogoUrl, dotLogo, flagBox, logoBox, logoUrl } from './logo.js'

test('logoUrl: 우선주 심볼의 $를 주소에 맞게 바꾼다', () => {
  assert.equal(logoUrl('us', 'BRK.B'), '/api/logos/us/BRK.B?v=5')
  assert.equal(logoUrl('us', 'BAC$E'), '/api/logos/us/BAC%24E?v=5')
  assert.equal(cutLogoUrl('us', 'BAC$E'), '/api/logos/us/BAC%24E?v=5&cut=1')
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

test('flagBox: 국기는 로고 오른쪽 아래에 걸치고 절반보다 작다', () => {
  assert.deepEqual(flagBox(28), { x: 18, y: 21, w: 13, h: 9 })
  for (const size of [28, 40, 56]) {
    const f = flagBox(size)
    assert.ok(f.w < size / 2 && f.x + f.w > size && f.y + f.h > size)
  }
})

test('dotLogo: 확대해 점이 커지면 서서히 나타나고, 고른 종목은 작아도 보인다', () => {
  assert.equal(dotLogo(10), null)
  assert.deepEqual(dotLogo(13), { size: 13 * 1.6, opacity: 0.5 })
  assert.deepEqual(dotLogo(20), { size: 32, opacity: 1 })
  assert.equal(dotLogo(300).size, 80)
  assert.deepEqual(dotLogo(5, true), { size: 24, opacity: 1 })
})
