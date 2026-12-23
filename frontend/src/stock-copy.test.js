// 종목 화면(JMC-67) 문장. 주 화면 작업이 copy.test.js를 크게 고치고 있어 충돌을 줄이려고 따로 둔다
import test from 'node:test'
import assert from 'node:assert/strict'
import * as c from './copy.js'

test('suspendedText', () => {
  assert.equal(c.suspendedText('2026-11-20'), '거래정지 또는 거래 없음 · 마지막 체결 2026-11-20')
  assert.equal(c.suspendedText(null), '거래정지 또는 거래 없음 · 체결 기록 없음')
})

test('attentionText', () => {
  assert.equal(c.attentionText({ ratio: 3.24, count_24h: 12 }), '24시간 기사 12건 · 평소의 3.2배')
})

test('largeKrw: 목록 거래대금 열은 억·조 단위로 줄인다', () => {
  assert.equal(c.largeKrw(56817188638820), '56.8조 원')
  assert.equal(c.largeKrw(2800000000), '28억 원')
  assert.equal(c.largeKrw(123456789), '1.2억 원')
  assert.equal(c.largeKrw(35000000), '3,500만 원')
  assert.equal(c.largeKrw(9000), '9,000원')
})

test('sectorMedianText: 표본은 값 개수(_n)로 쓰고 업종 종목 수(peers)는 따로 밝힌다', () => {
  assert.equal(c.sectorMedianText('op', 0.081, 120, 296), '업종 중앙값 +8.1% (값이 있는 120종목, 업종 296종목)')
  assert.equal(c.sectorMedianText('op', -0.02, 120, 296), '업종 중앙값 −2.0% (값이 있는 120종목, 업종 296종목)')
  assert.equal(c.sectorMedianText('sigma', 0.342, 290, 296), '업종 중앙값 34.2% (값이 있는 290종목, 업종 296종목)')
  assert.equal(c.sectorMedianText('op', null, 3, 7), '업종 중앙값 산출하지 않음 (값이 있는 종목이 5개보다 적음)')
})

// 새 문장을 만들면 여기에 더한다
const SAMPLES = () => [
  c.sectorMedianText('op', 0.081, 120, 296), c.sectorMedianText('op', null, 3, 7), c.sectorCompareNote('반도체·전자'),
  c.NO_SECTOR_NOTE,
  c.attentionText({ ratio: 3.24, count_24h: 12 }),
  c.suspendedText('2026-11-20'), c.suspendedText(null), c.SUSPENDED_PRICE_NOTE, c.SUSPENDED_BRANCH,
]

test('종목 화면 새 문장에 판정어가 없다', () => {
  const all = SAMPLES().join(' ')
  for (const w of c.BANNED_WORDS) assert.ok(!all.includes(w), w)
})
