import test from 'node:test'
import assert from 'node:assert/strict'
import { DISCLAIMER, FALLBACK_NOTE, GRADE_NAMES, PROFILES, formatKrw, formatPct, gradeName, gradeOf } from './copy.js'
import { GLOSSARY } from './glossary.js'

test('gradeOf 경계', () => {
  assert.equal(gradeOf(0), 1)
  assert.equal(gradeOf(19.99), 1)
  assert.equal(gradeOf(20), 2)
  assert.equal(gradeOf(80), 5)
  assert.equal(gradeOf(100), 5)
  assert.equal(gradeOf(null), null)
  assert.equal(gradeName(40), '보통')
})

test('금액·비율 형식', () => {
  assert.equal(formatKrw(1730000), '1,730,000원')
  assert.equal(formatKrw(1234.6), '1,235원')
  assert.equal(formatPct(0.152), '15.2%')
  assert.equal(formatPct(0.15), '15.0%')
})

test('문구에 판정어가 없다', () => {
  const all = [DISCLAIMER, FALLBACK_NOTE, ...GRADE_NAMES, ...Object.values(GLOSSARY).map((g) => g.desc), ...PROFILES.map((p) => p.desc)].join(' ')
  // 명세서 5.5와 CLAUDE.md '지켜야 할 규칙'의 판정어
  for (const w of ['좋', '나쁘', '안전', '싸', '비싸', '사라', '팔아라', '매수', '매도', '저평가', '고평가']) assert.ok(!all.includes(w), w)
})

test('투자성향 3개와 목표 변동성(명세서 3.6)', () => {
  assert.deepEqual(PROFILES.map((p) => p.value), ['stable', 'neutral', 'aggressive'])
  assert.deepEqual(PROFILES.map((p) => p.target), [0.08, 0.14, 0.22])
})
