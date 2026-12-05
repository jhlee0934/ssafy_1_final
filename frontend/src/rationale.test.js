import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { BANNED_WORDS, OVER_TARGET_NOTE, RATIONALE_NOTE } from './copy.js'
import { FACTS, SITUATION_KEYS, THEORIES, factText, theoryFor } from './rationale.js'

test('상황 키가 배치(recommend_score.py SITUATIONS)와 같다', () => {
  const src = readFileSync(new URL('../../pipelines/spark/recommend_score.py', import.meta.url), 'utf8')
  const keys = /SITUATIONS = \[([^\]]+)\]/.exec(src)[1].match(/"([a-z_0-9]+)"/g).map((s) => s.slice(1, -1))
  assert.deepEqual(SITUATION_KEYS, keys)
})

test('모든 키에 사실 문장과 이론이 두 개 이상 있다', () => {
  for (const key of SITUATION_KEYS) {
    assert.ok(FACTS[key], key)
    assert.ok(THEORIES.filter((t) => t.key === key).length >= 2, key)
  }
  assert.equal(THEORIES.filter((t) => t.key === 'ma_breakout_volume').length, 3)
  for (const t of THEORIES) for (const f of ['theory', 'who', 'year', 'text', 'info']) assert.ok(t[f], `${t.key} ${f}`)
})

test('하락 전환 사실만 EMA로 갈린다', () => {
  assert.notEqual(factText('ma_breakdown', { ema: true }), factText('ma_breakdown', { ema: false }))
  assert.match(factText('ma_breakdown', { ema: true }), /무게/)
  // 거래량 동반 돌파는 배치가 늘 EMA60으로 판정하고(명세서 3.9), 급증 기준은 1.5배 '이상'이다
  assert.match(factText('ma_breakout_volume', { ema: true }), /무게/)
  assert.match(factText('ma_breakout_volume', { ema: true }), /1\.5배 이상/)
  assert.equal(factText('ma_breakout', { ema: true }), factText('ma_breakout', { ema: false }))
  assert.equal(factText('none', { ema: false }), null)
})

test('같은 seed는 같은 이론, 없는 키는 null', () => {
  const a = theoryFor('momentum_12_1_high', 'us:ED:2026-12-02')
  assert.equal(a.key, undefined)
  assert.deepEqual(theoryFor('momentum_12_1_high', 'us:ED:2026-12-02'), a)
  assert.ok(THEORIES.some((t) => t.key === 'momentum_12_1_high' && t.text === a.text))
  assert.equal(theoryFor('none', 'us:ED:2026-12-02'), null)
})

test('seed가 달라지면 다른 이론도 나온다', () => {
  const seen = new Set()
  for (let n = 0; n < 100; n++) seen.add(theoryFor('ma_breakout_volume', `kr:${n}:2026-12-02`).theory)
  assert.ok(seen.size >= 2)
})

test('근거 문장에 판정어와 큰따옴표가 없다', () => {
  const all = [...Object.values(FACTS).flatMap((f) => (typeof f === 'string' ? [f] : Object.values(f))),
    ...THEORIES.flatMap((t) => [t.text, t.info])].join(' ')
  for (const w of BANNED_WORDS) assert.ok(!all.includes(w), w)
  assert.doesNotMatch(all, /["“”]/)
})

test('용어를 그대로 쓰지 않는다', () => {
  const all = [...Object.values(FACTS).flatMap((f) => (typeof f === 'string' ? [f] : Object.values(f))),
    ...THEORIES.map((t) => t.text)].join(' ')
  assert.doesNotMatch(all, /\d+일선|이평선|이동평균/)
})

test('모든 출처 설명은 같은 꼬리 문장으로 끝난다', () => {
  for (const t of THEORIES) assert.ok(t.info.endsWith('과거 경향이며 앞으로도 그렇다는 뜻은 아닙니다.'), t.theory)
})

test('이론 문장은 남의 관점으로만 쓰고 예측하지 않는다', () => {
  // 지환 12/05 답변: '○○에서는 이런 모습을 △△로 봅니다'처럼 쓰고 '오를 것입니다' 같은 예측형은 쓰지 않는다
  const all = [...Object.values(FACTS).flatMap((f) => (typeof f === 'string' ? [f] : Object.values(f))),
    ...THEORIES.map((t) => t.text)].join(' ')
  assert.doesNotMatch(all, /것입니다|겠습니다|전망|예상됩니다|기대됩니다/)
})

test('추천 목록 안내 문장에도 판정어가 없다', () => {
  for (const t of [RATIONALE_NOTE, OVER_TARGET_NOTE]) {
    assert.ok(t)
    for (const w of BANNED_WORDS) assert.ok(!t.includes(w), w)
  }
  assert.match(OVER_TARGET_NOTE, /조정안/)
})

test('주가가 평균선을 넘는 사실에 평균선끼리 엇갈리는 이론을 붙이지 않는다', () => {
  // 돌파·이탈은 종가와 60일 평균을 비교한다. 골든·데드크로스(짧은 평균과 긴 평균의 교차)를 붙이면 그 일이 난 것처럼 읽힌다
  for (const t of THEORIES.filter((x) => ['ma_breakout', 'ma_breakdown'].includes(x.key))) {
    assert.doesNotMatch(`${t.theory} ${t.text}`, /크로스|긴 기간 평균을|긴 기간 평균 아래/, t.theory)
  }
})
