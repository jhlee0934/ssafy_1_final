import test from 'node:test'
import assert from 'node:assert/strict'
import {
  BANNED_WORDS, DISCLAIMER, KEEP_CASH_NOTE, NOTHING_TO_DO, PROPOSAL_TO_CURATION_NOTE, US_BRANCHES_NOTE, FALLBACK_NOTE, GRADE_NAMES, GROUP_NAMES, PROFILES, PROFILE_NOTE, SAFE_HIGH_VOL_NOTE, assetLabel, formatDiff, formatKrw, formatKrwKo, signedPct, splitUnit, LOADING, PORTFOLIO_EMPTY, MARKETING_WORDS,
  formatPct, formatQuantity, gradeName, gradeOf, groupName, monthlyLossText, proposalNote, proposalStepText, remainingText,
  warningText, allocMarkText, nextCheckText, previewText, sentimentText, riskyText, cardRelation, trendDownText, riskyRowText, savedValueText, formatUsd, LEAVE_TITLE, LEAVE_BODY, SAVE_BLOCKED, SAVE_STALE, ROW_ADDED, ROW_REMOVED, RESTORE_SHORT, shortMoney,
} from './copy.js'
import {
  timeText, kstDate, HOME_TAGLINE, HOME_PRINCIPLES, BRAND_MEANING, LOGIN_REQUIRED_NOTE, ALERTS_DRAWER_NOTE, FEED_FALLBACK_NOTE, FEED_EMPTY, ALERTS_EMPTY, ALERTS_TAB_EMPTY, PORTFOLIO_GONE,
} from './copy.js'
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
  assert.equal(formatPct(-0.0004), '0.0%')
  assert.equal(formatPct(-0.012), '-1.2%')
  assert.equal(formatPct(undefined), 'NaN%')
})

test('문구에 판정어가 없다', () => {
  const all = [DISCLAIMER, FALLBACK_NOTE, SAFE_HIGH_VOL_NOTE, US_BRANCHES_NOTE, PROPOSAL_TO_CURATION_NOTE, monthlyLossText(1), ...Object.values(GROUP_NAMES), ...WARNINGS, ...GRADE_NAMES, ...Object.values(GLOSSARY).map((g) => g.desc), ...PROFILES.map((p) => p.desc), PROFILE_NOTE].join(' ')
  for (const w of BANNED_WORDS) assert.ok(!all.includes(w), w)
})

test('투자성향 3개, 고정 목표 숫자는 두지 않는다(명세서 3.6)', () => {
  assert.deepEqual(PROFILES.map((p) => p.value), ['stable', 'neutral', 'aggressive'])
  // 목표 변동성은 시장 지수 예측 σ × 배수라 화면 상수로 둘 수 없다. 숫자를 베끼면 백엔드 변경에 뒤처진다
  for (const p of PROFILES) assert.ok(!('target' in p) && !/\d/.test(p.desc), p.value)
  assert.ok(!/\d/.test(PROFILE_NOTE))
})

const RESULT = {
  sigma_p: 0.152,
  profile: { target_sigma: 0.14, asset_limit: 0.3, cluster_limit: 0.5 },
  assets: [{ market: 'kr', symbol: '005930', name: '삼성전자', risk_share: 0.42 },
    { cash_currency: 'USD', risk_share: 0.35 }],
  clusters: [{ cluster_id: 'kr-sector-반도체', name: '반도체', risk_share: 0.58 },
    { cluster_id: 'asset-bond', name: null, risk_share: 0.1 }],
}
const WARNINGS = [
  warningText({ type: 'sigma_over_target' }, RESULT, '중립형'),
  warningText({ type: 'asset_over_limit', market: 'kr', symbol: '005930' }, RESULT, '중립형'),
  warningText({ type: 'asset_over_limit', cash_currency: 'USD' }, RESULT, '중립형'),
  warningText({ type: 'cluster_over_limit', cluster_id: 'kr-sector-반도체' }, RESULT, '중립형'),
]

test('경고 문장(명세서 5.3)', () => {
  assert.deepEqual(WARNINGS, [
    '예상 변동성 15.2%가 중립형 기준 14.0%를 넘습니다',
    "'삼성전자' 자산의 위험 기여 42.0%가 한도 30.0%를 넘습니다",
    "'달러 현금' 자산의 위험 기여 35.0%가 한도 30.0%를 넘습니다",
    "'반도체' 묶음의 위험 기여 58.0%가 한도 50.0%를 넘습니다",
  ])
})

test('signedPct: 부호와 소수 첫째 자리', () => {
  assert.deepEqual([0.46, -0.435, 0, 0.0004].map(signedPct), ['+46.0%', '−43.5%', '0.0%', '0.0%'])
})

test('묶음·자산 이름', () => {
  assert.equal(groupName({ cluster_id: 'asset-bond', name: null }), '채권')
  assert.equal(groupName({ cluster_id: 'asset-index', name: null }), '시장 지수 ETF')
  assert.equal(groupName({ cluster_id: 'kr-sector-반도체', name: '반도체' }), '반도체')
  assert.equal(assetLabel({ cash_currency: 'KRW' }), '원화 현금')
  assert.equal(assetLabel({ market: 'kr', symbol: '005930', name: '삼성전자' }), '삼성전자')
  assert.equal(assetLabel({ market: 'us', symbol: 'AAPL', name: null }), 'AAPL')
  assert.equal(assetLabel({ market: 'us', symbol: 'CG', name: 'The Carlyle Group Inc. - Common Stock' }), 'The Carlyle Group Inc.')
})

test('주인공 숫자 아래 95% 문구는 손실이 0이면 붙이지 않는다', async () => {
  const { heroLossNote } = await import('./copy.js')
  assert.equal(heroLossNote(0), '')
  assert.match(heroLossNote(12_953_441), /^ · 20달 중 1달은 .+원보다 클 수 있음$/)
})

test('예상 월 손실 문장과 차이 표시', () => {
  assert.equal(monthlyLossText(122000), '95% 확률로 한 달 손실 122,000원 이내')
  assert.deepEqual(formatDiff(1500, 'krw'), { sign: '+', text: '1,500원' })
  assert.deepEqual(formatDiff(-0.012, 'pct'), { sign: '−', text: '1.2%p' })
  assert.deepEqual(formatDiff(0.25, 'num'), { sign: '+', text: '0.25' })
  assert.deepEqual(formatDiff(0, 'krw'), { sign: '', text: '' })
  assert.deepEqual(formatDiff(0.0001, 'pct'), { sign: '', text: '' })
})

test('큰 금액은 억·만 단위로 쓴다(1억 미만은 쉼표 원 단위)', () => {
  assert.equal(formatKrwKo(0), '0원')
  assert.equal(formatKrwKo(99_999_999), '99,999,999원')
  assert.equal(formatKrwKo(100_000_000), '1억 원')
  assert.equal(formatKrwKo(123_000_000), '1억 2,300만 원')
  assert.equal(formatKrwKo(123_456_789), '1억 2,346만 원')
  assert.equal(formatKrwKo(1_234_500_000_000), '1조 2,345억 원')
  assert.equal(formatKrwKo(-150_000_000), '−1억 5,000만 원')
})

test('숫자와 단위를 나눈다', () => {
  assert.deepEqual(splitUnit('1,730,000원'), { num: '1,730,000', unit: '원' })
  assert.deepEqual(splitUnit('1억 2,300만 원'), { num: '1억 2,300만', unit: '원' })
  assert.deepEqual(splitUnit('1.2%p'), { num: '1.2', unit: '%p' })
  assert.deepEqual(splitUnit('15.2%'), { num: '15.2', unit: '%' })
  assert.deepEqual(splitUnit('3.5배'), { num: '3.5', unit: '배' })
  assert.deepEqual(splitUnit('없음'), { num: '없음', unit: '' })
})

test('홍보 문구를 쓰지 않는다', () => {
  const all = [PORTFOLIO_EMPTY, LOADING, ...HOME_PRINCIPLES.flatMap((p) => [p.title, p.text])].join(' ')
  for (const w of [...MARKETING_WORDS, ...BANNED_WORDS]) assert.ok(!all.includes(w), w)
  assert.ok(!all.includes('!'))
})

test('종목 화면 가격·추세 문장', async () => {
  const c = await import('./copy.js')
  assert.equal(c.formatPrice(61200, 'KRW'), '61,200원')
  assert.equal(c.formatPrice(182.3, 'USD'), '$182.30')
  assert.equal(c.priceRangeText([61200, 74800], 'KRW', null), '90% 확률 범위 61,200~74,800원')
  assert.equal(c.priceRangeText([180.2, 200.1], 'USD', 1400), '90% 확률 범위 $180.20~$200.10(약 252,280~280,140원)')
  assert.ok(!c.priceRangeText([180.2, 200.1], 'USD', null).includes('약'))
  assert.equal(c.trendText(-0.12, 150), '200일선보다 12.0% 아래, 7개월째')
  assert.equal(c.trendText(0.034, 5), '200일선보다 3.4% 위, 5거래일째')
  assert.equal(c.penaltyText(7.4), '최근 1년 희석성 공시 +7.4점')
  assert.equal(c.opIncomeText(0.123), '영업이익 전년 같은 분기 대비 +12.3%')
  assert.equal(c.opIncomeText(-0.05), '영업이익 전년 같은 분기 대비 −5.0%')
})

test('종목 화면 문구에 판정어가 없다', async () => {
  const c = await import('./copy.js')
  const all = [...Object.values(c.FLAG_TEXT), c.US_PRICE_BRANCH_NOTE, c.CYCLICAL_NOTE, c.NOT_COMPUTED, c.PER_NOT_COMPUTED_NOTE,
    c.penaltyText(1), c.trendText(0.1, 30), c.opIncomeText(0.1), GLOSSARY.ma200.desc, GLOSSARY.per_position.desc].join(' ')
  for (const w of BANNED_WORDS) assert.ok(!all.includes(w), w)
})

test('점수 표시와 등급은 배치(risk_score.py grade_of)처럼 소수 여섯째 자리 반올림 뒤 내림', async () => {
  const c = await import('./copy.js')
  assert.equal(gradeOf(39.9999999), 3)
  assert.equal(c.displayScore(39.9999999), 40)
  assert.equal(c.displayScore(39.6), 39)
  assert.equal(gradeOf(39.6), 2)
})

test('formatQuantity: 정수는 천 단위, 소수는 최대 6자리', () => {
  assert.equal(formatQuantity(1600000), '1,600,000')
  assert.equal(formatQuantity(1.5399411), '1.539941')
})

const PROP = { steps: ['allocation'], unresolved: true, after: { sigma_p: 0.091 },
  assets: [{ market: 'kr', symbol: '005930', name: '삼성전자' }] }
const PROP_RESULT = { profile: { target_sigma: 0.08, asset_limit: 0.2, cluster_limit: 0.4 },
  clusters: [{ cluster_id: 'kr-7', name: '반도체' }] }

test('proposalNote: 빈 steps·남은 초과·모두 해소', () => {
  // 바꾼 수량이 없으면 unplaced 사유로 이유를 고르고, 사유가 없으면 원인을 짐작하지 않는다
  assert.equal(proposalNote({ steps: [], unresolved: true }), '지금 수량으로는 아래 항목을 풀 수 없습니다')
  assert.equal(proposalNote({ steps: [], unresolved: true, unplaced: [{ group: 'stock', amount_krw: 1, reason: 'no_krw_cash' }] }),
    '모자란 자산군을 채울 원화 현금이 없어 바꿀 수량이 없습니다')
  assert.equal(proposalNote({ steps: [], unresolved: true, unplaced: [{ group: 'bond', amount_krw: 1, reason: 'no_growable' }] }),
    '늘릴 수 있는 보유 자산이 없어 바꿀 수량이 없습니다')
  const both = [{ group: 'stock', amount_krw: 1, reason: 'no_krw_cash' }, { group: 'stock', amount_krw: 1, reason: 'no_growable' }]
  assert.equal(proposalNote({ steps: [], unresolved: true, unplaced: both }), '늘릴 수 있는 보유 자산이 없어 바꿀 수량이 없습니다')
  assert.equal(proposalNote(PROP), '이 수량으로 바꿔도 아래 항목은 기준을 넘습니다')
  assert.equal(proposalNote({ steps: ['allocation'], unresolved: false }), null)
  assert.equal(proposalNote({ steps: [], unresolved: false }), '지금 표는 기준을 넘지 않아 바꿀 수량이 없습니다')
})

test('allocation_off: 경고와 남은 항목 문장', () => {
  const w = { type: 'allocation_off', group: 'stock', current: 0.82, applied: 0.69 }
  assert.equal(warningText(w, RESULT, '중립형'), '주식 비율 82.0%가 이번 기준 69.0%에서 5%p 넘게 벗어났습니다')
  assert.equal(allocMarkText(w), '목표 69.0%보다 13.0%p 많습니다')
  assert.equal(allocMarkText({ current: 0.2, applied: 0.3 }), '목표 30.0%보다 10.0%p 적습니다')
  assert.equal(remainingText({ ...w, group: 'cash', current: 0.3, applied: 0.15 }, PROP, PROP_RESULT, '안정형'),
    '조정 뒤 현금 비율 30.0%가 이번 기준 15.0%에서 5%p 넘게 벗어납니다')
})

test('remainingText: 세 종류, 묶음 이름은 evaluate clusters에서, 없으면 groupName', () => {
  assert.equal(remainingText({ type: 'sigma_over_target' }, PROP, PROP_RESULT, '안정형'), '조정 뒤 예상 변동성 9.1%가 안정형 기준 8.0%를 넘습니다')
  assert.equal(remainingText({ type: 'asset_over_limit', market: 'kr', symbol: '005930' }, PROP, PROP_RESULT, '안정형'), "'삼성전자' 한 자산의 위험 기여가 기준 20.0%를 넘습니다")
  assert.equal(remainingText({ type: 'cluster_over_limit', cluster_id: 'kr-7' }, PROP, PROP_RESULT, '안정형'), "'반도체' 묶음의 위험 기여가 기준 40.0%를 넘습니다")
  assert.match(remainingText({ type: 'cluster_over_limit', cluster_id: 'asset-bond' }, PROP, PROP_RESULT, '안정형'), /'채권' 묶음/)
})

test('조정안 문장에 판정어·권유어가 없다', () => {
  const texts = [proposalStepText('allocation'), proposalStepText('concentration'), proposalNote({ steps: [], unresolved: true }), proposalNote(PROP),
    ...['no_krw_cash', 'no_growable'].map((reason) => proposalNote({ steps: [], unresolved: true, unplaced: [{ reason }] }))]
  for (const t of texts) assert.doesNotMatch(t, /좋|나쁘|안전|싸다|비싸|사라|팔아|사세요|파세요|줄이세요/)
})

test('remainingText: 시장만 다른 같은 이름 묶음은 시장을 붙인다', () => {
  const result = { ...PROP_RESULT, clusters: [
    { cluster_id: 'kr-sector-반도체·전자', name: '반도체·전자' }, { cluster_id: 'us-sector-반도체·전자', name: '반도체·전자' },
  ] }
  assert.match(remainingText({ type: 'cluster_over_limit', cluster_id: 'us-sector-반도체·전자' }, PROP, result, '안정형'), /'반도체·전자 \(미국\)' 묶음/)
})

test('알림 문장 6종(명세서 4.5)과 판정어 없음', async () => {
  const { alertText } = await import('./copy.js')
  const cases = [
    [{ type: 'surge', payload: { name: '삼성전자', price: 72300, currency: 'KRW', day_return: -0.042, multiple: 3.14 } },
      '삼성전자 72,300원(−4.2%) · 평소 하루 변동의 3.1배'],
    [{ type: 'stoploss', payload: { name: 'AAPL', price: 181.5, currency: 'USD', stop_price: 185 } },
      'AAPL $181.50 · 손절선 $185.00 아래로 내려왔습니다'],
    [{ type: 'disclosure', payload: { name: '삼성전자', title: '주요사항보고서' } }, '삼성전자 · 주요사항보고서'],
    [{ type: 'checkup', payload: { reasons: ['allocation', 'risky'] } }, '오늘 점검에서 조정할 것이 있습니다: 자산 비율이 허용 폭을 벗어남, 위험 종목'],
    [{ type: 'urgent', payload: { reason: 'suspended', name: '에코프로' } }, '에코프로 거래가 정지되었습니다'],
    [{ type: 'urgent', payload: { reason: 'allocation', group: 'stock', current: 0.72, applied: 0.6 } }, '주식 비율 72.0%가 이번 기준 60.0%에서 10%p 넘게 벗어났습니다'],
    [{ type: 'sentiment', payload: { zone: 'extreme_fear', score: 22.4, stock_from: 0.75, stock_to: 0.81, cash_krw: 2300000 } },
      '시장 심리가 극단적 공포 구간(22)에 들어섰습니다. 이번 기준 주식 비율이 75.0% → 81.0%가 되어, 현금 2,300,000원을 채울 자리가 생겼습니다.'],
    [{ type: 'sentiment', payload: { zone: 'greed', score: 70, stock_from: 0.6, stock_to: 0.55, cash_krw: -500000 } },
      '시장 심리가 탐욕 구간(70)에 들어섰습니다. 이번 기준 주식 비율이 60.0% → 55.0%가 되어, 500,000원을 현금으로 둘 몫이 생겼습니다.'],
    [{ type: 'sentiment', payload: { zone: 'fear', score: 35, stock_from: 0.6, stock_to: 0.6, cash_krw: 0 } }, '시장 심리가 공포 구간(35)에 들어섰습니다.'],
  ]
  for (const [alert, want] of cases) {
    const got = alertText(alert)
    assert.equal(got, want)
    for (const w of BANNED_WORDS) assert.ok(!got.includes(w), `${w}: ${got}`)
    assert.doesNotMatch(got, /기회|지금 사|지금 팔/)
  }
})

test('알림 payload에 필드가 빠지면 기본 문장', async () => {
  const { alertText } = await import('./copy.js')
  assert.equal(alertText({ type: 'surge', payload: { name: '삼성전자', price: 72300, currency: 'KRW', day_return: -0.04 } }), '새 알림이 있습니다')
  assert.equal(alertText({ type: 'disclosure', payload: { name: '삼성전자' } }), '새 알림이 있습니다')
  assert.equal(alertText({ type: 'checkup' }), '새 알림이 있습니다')
  // 숫자가 null이면 '0.0%'처럼 그럴듯한 값을 쓰지 않는다
  assert.equal(alertText({ type: 'urgent', payload: { reason: 'allocation', group: 'stock', current: null, applied: 0.6 } }), '새 알림이 있습니다')
  // 자유 문장에 'null'이 들어 있어도 기본 문장으로 바꾸지 않는다
  assert.equal(alertText({ type: 'disclosure', payload: { name: 'ACME', title: 'Notice of annulled offering' } }), 'ACME · Notice of annulled offering')
})

test('점검 카드 문장', () => {
  assert.equal(nextCheckText('2027-02-03'), '2월 3일')
  assert.equal(sentimentText({ score: 78.4, zone: 'greed' }), '시장 심리 탐욕(78)')
  assert.equal(sentimentText({ score: 50, zone: null }), '시장 심리 지수 없음')
  assert.equal(sentimentText(null), '시장 심리 지수 없음')
})

test('위험 종목·카드 관계·하락 전환 문장은 판정어 없이', () => {
  const texts = [
    riskyText({ name: 'X', reasons: ['rec_risk_over_cap', 'suspended'] }),
    cardRelation({ market: 'kr', style_name: '성장·기술' }), cardRelation({ market: 'us', style_name: '경기 방어' }),
    trendDownText({ name: '삼성전자', trend_down: { ema: false } }), KEEP_CASH_NOTE, NOTHING_TO_DO, PROPOSAL_TO_CURATION_NOTE]
  for (const t of texts) for (const w of BANNED_WORDS) assert.ok(!t.includes(w), `${t} / ${w}`)
  assert.match(riskyText({ name: 'X', reasons: ['rec_risk_over_cap'] }), /하락·재무 점수가 높아/)
  assert.equal(cardRelation({ market: 'kr', style_name: '성장·기술' }), "'성장·기술' 묶음의 국내 후보 중 시가총액 상위 종목")
  assert.equal(cardRelation({ market: 'us', style_name: '경기 방어' }), "'경기 방어' 묶음의 미국 후보 중 시가총액 상위 종목")
  assert.match(riskyText({ name: 'X', reasons: ['suspended'] }), /수량은 그대로 두었습니다$/)
  // 덜었거나 늘렸으면 '그대로'라고 쓰지 않는다(MR !78 리뷰)
  const grown = riskyText({ name: 'X', reasons: ['suspended'] }, 'grow')
  const taken = riskyText({ name: 'X', reasons: ['suspended'] }, 'take')
  assert.match(grown, /조정안이 이 종목을 늘렸습니다$/)
  assert.match(taken, /조정안이 이 종목을 줄였습니다$/)
  for (const t of [grown, taken]) for (const w of BANNED_WORDS) assert.ok(!t.includes(w), `${t} / ${w}`)
  assert.match(trendDownText({ name: '삼성전자', trend_down: { ema: false } }), /^삼성전자: 최근 10거래일 안에 최근 60일 평균/)
})

test('내 정보 미리 보기 문장', () => {
  const t = previewText({ applied: { stock: 0.69, bond: 0.15, cash: 0.16 }, target_sigma: 0.224, sentiment: { score: 78.2, zone: 'greed' } })
  assert.equal(t, '지금 시장 심리(탐욕 78)를 반영하면 주식 69% / 채권 15% / 현금 16%, 예상 변동성 목표 22.4%')
  // 시장별 값과 몫이 있으면 어느 시장 기준인지 밝힌다
  const mixed = (markets, market_share) => previewText({ applied: { stock: 0.56, bond: 0.3, cash: 0.14 }, target_sigma: 0.21, sentiment: { score: 42.6, zone: 'fear', markets }, market_share })
  assert.match(mixed({ kr: 48.9, us: 35.4 }, { kr: 0.534, us: 0.466 }), /^지금 시장 심리\(국내 49·미국 35 지수를 내 시장 비중 53:47 비율로 섞어 공포 43\)를 반영하면/)
  assert.match(mixed({ kr: 42.6, us: null }, { kr: 0.5, us: 0.5 }), /^지금 시장 심리\(국내 공포 43\)/)
  assert.equal(previewText({ applied: { stock: 0.55, bond: 0.3, cash: 0.15 }, target_sigma: 0.2, sentiment: { score: 50, zone: null } }),
    '시장 심리 지수가 없어 기준 비율 그대로 주식 55% / 채권 30% / 현금 15%, 예상 변동성 목표 20.0%')
  for (const w of BANNED_WORDS) assert.ok(!t.includes(w), w)
})

test('성과 화면 문구에 판정어가 없다', async () => {
  const c = await import('./copy.js')
  const all = [c.NO_SNAPSHOT, c.SHORT_HISTORY, c.NOT_AVAILABLE, c.SIM_LIMIT_NOTE, c.SIM_TRADES_NOTE, ...c.BENCHMARKS.map((b) => b.label), ...c.PERIODS.map((p) => p.label)].join(' ')
  for (const w of BANNED_WORDS) assert.ok(!all.includes(w), w)
  assert.equal(c.pctOrNa(null), c.NOT_AVAILABLE)
  assert.equal(c.pctOrNa(0.152), '15.2%')
  assert.equal(c.ratioText({ stock: 0.4996, bond: 0.3002, cash: 0.2003 }), '주식 50% / 채권 30% / 현금 20%')
  assert.equal(c.periodText(12), '1년')
})

test('sentimentZoneText', async () => {
  const { sentimentZoneText } = await import('./copy.js')
  assert.equal(sentimentZoneText({ zone: 'greed', score: 73.48 }), '시장 심리 탐욕(73)')
})

test('tradeText: 현금과 종목 수량 변화', async () => {
  const { tradeText, BANNED_WORDS: B } = await import('./copy.js')
  assert.equal(tradeText({ cash_currency: 'KRW', quantity_before: 2700976, quantity_after: 3177271 }), '원화 현금 2,700,976원 → 3,177,271원')
  const s = tradeText({ cash_currency: null, name: ' 케이씨텍 ', symbol: '281820', quantity_before: 47, quantity_after: 12 })
  assert.equal(s, '케이씨텍 47주 → 12주')
  for (const w of B) assert.ok(!s.includes(w), w)
})

test('성과 화면 추가 문구: 판정어 없음, 벤치마크별 조사', async () => {
  const c = await import('./copy.js')
  const all = [c.perfChartNote(true), c.perfChartNote(false), c.PERF_SUMMARY_TITLE, c.VOL_STATE_TITLE, c.SIM_CHART_NOTE, c.NO_SIMULATION,
    ...['empty', 'short_history', 'unavailable'].map(c.perfSummaryEmptyText), ...['llm', 'rule'].map((source) => c.perfSummarySourceText({ source, from: 'a', as_of: 'b' })),
    ...[0.1, 0.3].flatMap((v) => Object.values(c.volState(v, 0.2, '중립형'))), c.simIntro('중립형'),
    ...Object.values(c.CHECK_STATUS), ...c.BENCHMARKS.map((b) => b.only)].join(' ')
  for (const w of BANNED_WORDS) assert.ok(!all.includes(w), w)
  assert.equal(c.volState(0.2, 0.2, '중립형').label, '안정 범위 안')
  assert.equal(c.volState(0.21, 0.2, '중립형').label, '기준 상회')
  const tag = (months, whole, from) => c.perfTag({ months, whole, from, as_of: '2026-12-08' })
  assert.deepEqual([tag(null, true, '2022-01-03'), tag(null, true, '2026-01-03'), tag(36, false, '2023-12-08'), tag(6, false, '2026-06-08')], ['2022~2026', '2026', '최근 3년', '최근 6개월'])
  // 이력이 두 달뿐이면 3년을 골라도 '최근 3년'이라 하지 않는다
  assert.equal(tag(36, true, '2026-10-20'), '2026')
  assert.equal(c.benchmarkOf('spy').only, 'S&P 500 (SPY)만 보유')
  assert.equal(c.benchmarkOf(undefined).label, 'KODEX 200')
})

test('timeText: KST, 하루 안은 상대, 넘으면 날짜, 공시는 날짜만', () => {
  const now = new Date('2026-12-10T06:00:00Z') // KST 15:00
  assert.equal(timeText('2026-12-10T05:59:40Z', { now }), '방금')
  assert.equal(timeText('2026-12-10T05:30:00Z', { now }), '30분 전')
  assert.equal(timeText('2026-12-10T03:00:00Z', { now }), '3시간 전')
  assert.equal(timeText('2026-12-09T05:00:00Z', { now }), '12월 9일')
  // 공시: 접수일 KST 0시. 오늘 것은 '오늘', 상대 시각을 쓰지 않는다
  assert.equal(timeText('2026-12-10T00:00:00+09:00', { now, dateOnly: true }), '오늘')
  assert.equal(timeText('2026-12-09T00:00:00+09:00', { now, dateOnly: true }), '12월 9일')
  // KST 날짜 경계: UTC로는 9일이지만 KST로는 10일
  assert.equal(timeText('2026-12-09T15:30:00Z', { now, dateOnly: true }), '오늘')
  assert.equal(timeText('2025-12-31T00:00:00+09:00', { now, dateOnly: true }), '2025년 12월 31일')
})

test('첫 화면·피드·알림 문장에 판정어가 없다', () => {
  const all = [HOME_TAGLINE, ...HOME_PRINCIPLES.flatMap((p) => [p.title, p.text]),
    BRAND_MEANING, LOGIN_REQUIRED_NOTE, ALERTS_DRAWER_NOTE,
    FEED_FALLBACK_NOTE, FEED_EMPTY, ALERTS_EMPTY, ALERTS_TAB_EMPTY, PORTFOLIO_GONE].join(' ')
  for (const w of BANNED_WORDS) assert.ok(!all.includes(w), w)
  assert.ok(!all.includes('위험도'))
  assert.equal(HOME_PRINCIPLES.length, 3)
})

test('군집 화면 문장', async () => {
  const c = await import('./copy.js')
  assert.equal(c.heldRiskText(0.58), '내 포트폴리오 위험 기여 58.0%')
  // members는 핵심 소속만이라(약한 소속 제외) '시가총액 상위 n개'로 쓰면 빠진 까닭이 틀린다
  assert.equal(c.membersNote(12, 25), '소속 25종목 중 핵심 소속 12개를 시가총액 순으로 보여 줍니다')
  assert.equal(c.membersNote(3, 3), null)
  // 색만으로 전하지 않는다(명세서 5.5): 원 설명·고르기 상자에 등급 이름을 글자로 둔다
  assert.equal(c.bubbleTitle({ name: '반도체 · 삼성전자', size: 40, grade: 3, change: -0.0123, held: 2 }),
    '반도체 · 삼성전자\n40종목 · 변동성 40~50%\n어제 등락 중앙값 -1.2%\n내 종목 2개')
  assert.equal(c.bubbleTitle({ name: '은행', size: 30, grade: null, change: null, held: 0 }), '은행\n30종목 · 변동성 없음')
  assert.equal(c.clusterOption({ name: '은행', size: 30, sigma: 0.7 }), '은행 (30종목 · 변동성 65% 이상)')
  assert.equal(c.clusterOption({ name: '은행', size: 30, sigma: null }), '은행 (30종목 · 변동성 없음)')
  // 고정 5단계: 경계값은 위 단계(0.3은 30~40%)
  assert.deepEqual([0.29, 0.3, 0.4, 0.5, 0.649, 0.65, null].map(c.volStep), [1, 2, 3, 4, 4, 5, null])
  assert.deepEqual(c.clusterStats({ sigma: 0.452, sigma_n: 38, change_1d: 0.0123, change_1d_n: 37, score: 41.5, score_n: 36 }).map((x) => [x.value, x.note]),
    [['45.2%', '40~50% · 38종목'], ['+1.2%', '37종목'], ['41점', '보통 · 36종목']])
  assert.deepEqual(c.clusterStats({ sigma: null, sigma_n: 0, change_1d: null, change_1d_n: 0, score: null, score_n: 0 }).map((x) => x.value), ['-', '-', '-'])
  assert.deepEqual([0, -0.0004, 0.0004, -0.0006].map(c.signedChange), ['0.0%', '0.0%', '0.0%', '-0.1%'])
  assert.equal(c.memberTitle({ name: '삼성전자', role: 'hub', held: true, cap: 4.12e14, fit: 0.414 }), '삼성전자 · 시가총액 412조 원 · 대표성 0.41 · 중심 · 보유')
  assert.equal(c.memberTitle({ name: 'Micron', role: 'core', held: false, cap: null }), 'Micron')
  const all = [c.CLUSTER_INTRO, c.CLUSTER_SCOPE_NOTE, c.CLUSTER_UNAVAILABLE, c.FALLBACK_BRANCH_NOTE,
    c.CLUSTER_MAP_NOTE, c.CLUSTER_ZOOM_HINT, ...c.clusterStats({ sigma: 0.5, sigma_n: 1, change_1d: 0, change_1d_n: 1, score: 50, score_n: 1 }).flatMap((x) => [x.label, x.note]), c.heldRiskText(0.1), c.membersNote(1, 2), ...Object.values(c.ROLE_NAMES)].join(' ')
  for (const w of BANNED_WORDS) assert.ok(!all.includes(w), w)
})

test('kstDate: UTC 시각을 KST 날짜로 바꾼다', () => {
  // 공시 접수일 KST 0시는 UTC로 전날 15시다
  assert.equal(kstDate('2026-11-15T15:00:00Z'), '2026-11-16')
  assert.equal(kstDate('2026-12-07T23:30:00+00:00'), '2026-12-08')
  assert.equal(kstDate('2026-12-08T05:00:00Z'), '2026-12-08')
})

test('주 화면 2차 개편 문장: 범위·기준·다음 점검', async () => {
  const c = await import('./copy.js')
  assert.equal(c.manRangeText(3724365, 5159797), '372만 ~ 516만 원')
  assert.equal(c.manRangeText(1000, 2000), '1,000원 ~ 2,000원')
  const base = { stock: 0.55, bond: 0.3, cash: 0.15 }
  assert.equal(c.allocBasisText({ base, applied: base, sentiment: null }), '초록 상자는 이번 기준 비율로, 기본 비율 55 · 30 · 15입니다.')
  assert.match(c.allocBasisText({ base, applied: { stock: 0.563, bond: 0.3, cash: 0.137 }, sentiment: { zone: 'fear', score: 31.1 } }), /보유 시장 비중으로 섞은 시장 심리 공포\(31\)를 반영한 값입니다\.$/)
  assert.equal(c.nextCheckLine('2027-05-02', 6), '다음 점검 5월 2일 · 6개월마다')
  const all = [c.HOLDINGS_ERROR_NOTE, c.PORTFOLIO_EMPTY].join(' ')
  for (const w of [...c.BANNED_WORDS, ...c.MARKETING_WORDS]) assert.ok(!all.includes(w), w)
})

test('copy.js가 내보내는 문장과 예시 인자로 만든 문장에 판정어가 없다(새 문구도 따로 등록하지 않아도 걸린다)', async () => {
  const c = await import('./copy.js')
  const strings = []
  // 문장을 만드는 함수는 흔한 모양의 인자로 한 번씩 불러 본다. 다른 모양을 받아 던지는 함수는 넘긴다(위 개별 테스트가 본다)
  const SAMPLES = [['삼성전자', 0.12, 0.2], [3], [0.1]]
  const walk = (v) => {
    if (typeof v === 'string') strings.push(v)
    else if (typeof v === 'function') for (const args of SAMPLES) { try { const r = v(...args); if (typeof r === 'string') strings.push(r) } catch { /* 넘김 */ } }
    else if (Array.isArray(v)) v.forEach(walk)
    else if (v && typeof v === 'object') Object.values(v).forEach(walk)
  }
  for (const [k, v] of Object.entries(c)) if (k !== 'BANNED_WORDS' && k !== 'MARKETING_WORDS') walk(v)
  assert.ok(strings.length > 100)
  for (const s of strings) for (const w of BANNED_WORDS) assert.ok(!s.includes(w), `${w}: ${s}`)
})

test('시장 심리 칸과 계산 방법 문장', async () => {
  const c = await import('./copy.js')
  assert.equal(c.marketSentimentText({ zone: 'fear', score: 38.2, score_5d: 41.04 }), '공포 41')
  assert.equal(c.marketSentimentText(null), '아직 없음')
  // 5일 평균이 아직 없으면 구간도 없다(명세서 3.10)
  assert.equal(c.marketSentimentText({ zone: null, score: 50, score_5d: null }), '아직 없음')
  assert.equal(c.methodText('har@1+lw@1+cluster@2+sector_fallback'),
    '변동성 예측: 과거 하루·한 주·한 달 변동성(HAR) · 종목 간 상관: 수축 추정(Ledoit-Wolf) · 묶음: 함께 움직이는 종목끼리 · 묶음이 없는 종목은 업종으로')
  assert.equal(c.methodText('new@9+lw@1'), '종목 간 상관: 수축 추정(Ledoit-Wolf)')
  assert.equal(c.methodText(undefined), '')
  // 모르는 코드만 오면 빈 문자열이고, SummaryBand는 이때 '계산 방법'을 숨긴다
  assert.equal(c.methodText('new@9'), '')
  assert.equal(c.marketSentimentText({ zone: 'extreme_greed', score_5d: 80.4 }), '극단적 탐욕 80')
  assert.equal(c.marketSentimentText({ zone: 'panic', score_5d: 10 }), '아직 없음')
  assert.ok(!c.allocBasisText({ base: { stock: 0.5, bond: 0.3, cash: 0.2 }, applied: { stock: 0.5, bond: 0.3, cash: 0.2 } }).includes('검은'))
})

test('뉴스·공시 요약 문장은 숫자를 옮긴 사실만 쓴다(명세서 4.3 digest)', async () => {
  const { newsDigestText, disclosureDigestText, feedSummaryLines, digestAsOfText, BANNED_WORDS, EVENT_NAMES } = await import('./copy.js')
  const slot = '2026-12-15T01:00:00+09:00'
  assert.equal(newsDigestText({ count_24h: 12, count_7d: 30, ratio: 3, latest_at: 'x' }, slot), '12/15 01시까지 24시간 기사 12건, 7일 30건으로 평소(직전 7일 하루 평균)의 3.0배입니다.')
  // 배수가 없으면(문턱 미만·직전 자료 부족) 건수만
  assert.equal(newsDigestText({ count_24h: 2, count_7d: 9, ratio: null, latest_at: 'x' }, slot), '12/15 01시까지 24시간 기사 2건, 7일 9건입니다.')
  assert.equal(newsDigestText({ count_24h: 0, count_7d: 0, ratio: null, latest_at: '2026-11-24T20:00:00Z' }), '최근 7일 기사가 없습니다. 마지막 기사는 11/25입니다.')
  assert.equal(newsDigestText({ count_24h: 0, count_7d: 0, ratio: null, latest_at: null }), '받은 기사가 없습니다.')
  assert.equal(newsDigestText(null), null)
  // 01시 창 뒤에만 기사가 있으면 '없다'가 아니라 그 뒤 새 기사가 있다고 쓴다(아래 이야기 목록과 어긋나지 않게)
  const asOf = '2026-12-15T01:00:00+09:00'
  assert.equal(newsDigestText({ count_24h: 0, count_7d: 0, ratio: null, latest_at: '2026-12-15T03:00:00Z' }, asOf), '12/15 01시까지 7일 동안 기사가 없었고, 그 뒤 새 기사가 있습니다.')
  assert.equal(newsDigestText({ count_24h: 0, count_7d: 0, ratio: null, latest_at: '2026-11-24T20:00:00Z' }, asOf), '최근 7일 기사가 없습니다. 마지막 기사는 11/25입니다.')
  const d = { days: 30, count: 4, latest: { filed_at: '2026-12-13T15:00:00Z', title: '분기보고서' },
    events: [{ event_type: 'dilution', count: 2 }, { event_type: 'new_kind', count: 1 }] }
  assert.equal(disclosureDigestText(d), "최근 30일 공시 4건, 이 중 희석성 공시 2건, 기타 주의 공시 1건입니다. 가장 최근은 12/14 '분기보고서'입니다.")
  assert.equal(disclosureDigestText({ days: 30, count: 0, events: [], latest: null }), '최근 30일 공시가 없습니다.')
  assert.equal(digestAsOfText('2026-12-15T01:00:00+09:00'), '기사 건수 기준 12/15 01시')
  const lines = feedSummaryLines({ event_days: 7, as_of: '2026-12-15T01:00:00+09:00',
    busy: [{ market: 'kr', symbol: '005930', name: '삼성전자', ratio: 3 }],
    events: [{ market: 'us', symbol: 'X', name: null, event_type: 'late_filing', filed_at: '2026-12-04T05:00:00Z' }] })
  assert.deepEqual(lines, ['기사가 평소보다 많은 종목: 삼성전자 3.0배 (기사 건수 기준 12/15 01시)', '최근 7일 주의 공시: X 보고서 제출 지연(12/04)'])
  assert.deepEqual(feedSummaryLines(null), [])
  const { STORIES_TITLE, storyCountText } = await import('./copy.js')
  assert.equal(storyCountText(17), '같은 이야기 기사 17건')
  const { FEED_STORIES_TITLE, storyWhoText } = await import('./copy.js')
  const sym = (symbol, name) => ({ market: 'kr', symbol, name })
  assert.equal(storyWhoText({ count: 4, symbols: [sym('005930', '삼성전자')] }), '삼성전자 · 기사 4건')
  assert.equal(storyWhoText({ count: 9, symbols: [sym('a', 'A'), sym('b', 'B'), sym('c', null)] }), 'A·B 등 · 기사 9건')
  const { FEED_BRIEF_TITLE, FEED_LIST_TITLE, FEED_LIST_ORDER, feedQuietText } = await import('./copy.js')
  // 기사가 평소보다 많은 종목이 없다는 말은 AI 요약 칸이 쓰므로, 이 줄은 공시만 말한다(같은 말이 두 번 나오지 않게)
  assert.equal(feedQuietText(7), '보유·즐겨찾기 종목에 최근 7일 주의 공시가 난 곳이 없습니다.')
  // 접힌 줄은 AI 요약이 센 건수와 같은 숫자를 쓰고, 그 숫자가 없으면(로그인 전·하루 상한) 01시 건수를 쓴다
  const { DIGEST_BASIS, newsGist } = await import('./copy.js')
  const digest = { as_of: slot, news: { count_24h: 0, count_7d: 620, ratio: null, latest_at: 'x' } }
  assert.equal(newsGist(digest, { summary: '- a', count: 288, to: '2026-12-15T15:00:00+09:00' }), '12/15 15시까지 24시간 기사 288건')
  for (const s of [null, 'loading', { summary: null, reason: 'daily_limit' }]) assert.equal(newsGist(digest, s), '12/15 01시까지 24시간 기사 0건, 7일 620건입니다.')
  assert.equal(newsGist(null, null), '')
  const all = [...lines, ...Object.values(EVENT_NAMES), newsDigestText({ count_24h: 1, count_7d: 1, ratio: 1 }, slot), DIGEST_BASIS, STORIES_TITLE, storyCountText(2), FEED_STORIES_TITLE,
    FEED_BRIEF_TITLE, FEED_LIST_TITLE, FEED_LIST_ORDER, feedQuietText(7)].join(' ')
  for (const w of BANNED_WORDS) assert.ok(!all.includes(w), w)
})

test('편집 서랍 문구: 위험 종목 경고, 저장값, 달러', () => {
  assert.equal(riskyRowText(['suspended', 'rec_risk_over_cap']), '기준일에 체결이 없어, 하락·재무 점수가 높아 투자성향 기준을 넘는 위험 종목으로 봅니다. 조정안에서 빼고 계산해 볼 수 있습니다.')
  // 모르는 이유 코드는 코드 이름을 내보이지 않고 기본 문구만 쓴다
  assert.equal(riskyRowText(['new_reason']), '투자성향 기준을 넘는 위험 종목으로 봅니다. 조정안에서 빼고 계산해 볼 수 있습니다.')
  assert.equal(savedValueText('10', '15'), '10 → 15')
  assert.equal(savedValueText('', '70000'), '없음 → 70,000')
  assert.equal(savedValueText(1500000, '2,000,000.5'), '1,500,000 → 2,000,000.5')
  assert.equal(savedValueText('', 'abc'), '없음 → abc')
  assert.equal(formatUsd(1234.5), '$1,234.5')
  assert.equal(formatUsd(12345.678), '$12,345.68')
  for (const t of [LEAVE_TITLE, LEAVE_BODY, SAVE_BLOCKED, SAVE_STALE, ROW_ADDED, ROW_REMOVED, RESTORE_SHORT, riskyRowText(['suspended'])]) {
    for (const w of BANNED_WORDS) assert.ok(!t.includes(w), `${t}: ${w}`)
  }
})

test('적립식 문구에 판정어가 없다', async () => {
  const c = await import('./copy.js')
  const all = [c.DCA_LIMIT_NOTE, ...c.DCA_MODES.map((m) => m.label),
    c.dcaCaption({ paid_krw: 3000000, gain: 0.12, shares: 84, cash_krw: 0, start: '2020-01-02', as_of: '2026-12-15', buys: 84 }), c.DCA_NO_SHARE].join(' ')
  for (const w of [...c.BANNED_WORDS, ...c.MARKETING_WORDS]) assert.ok(!all.includes(w), w)
  assert.match(c.dcaCaption({ paid_krw: 3000000, gain: -0.05, shares: 84, cash_krw: 0, start: '2020-01-02', as_of: '2026-12-15', buys: 84 }), /−5\.0%/)
})

test('적립식 캡션은 보유 주식 수와 남은 현금을 밝히고 매수 달 수를 센다', async () => {
  const c = await import('./copy.js')
  // 정액이 한 주 값에 못 미치면 평가액 대부분이 현금이라, 숫자가 종목 결과처럼 읽히지 않게 함께 쓴다
  assert.equal(c.dcaCaption({ paid_krw: 39600000, gain: 2.3412, shares: 1180, cash_krw: 52300, start: '2016-01-04', as_of: '2026-12-07', buys: 132 }),
    '지불액 39,600,000원 · 지불액 대비 +234.1% · 보유 1,180주 · 남은 현금 52,300원 · 2016-01-04부터 2026-12-07까지 132개월')
  // 1주 방식은 현금이 0이라 빼고 쓴다
  assert.equal(c.dcaCaption({ paid_krw: 3000000, gain: 0.12, shares: 84, cash_krw: 0, start: '2020-01-02', as_of: '2026-12-15', buys: 84 }),
    '지불액 3,000,000원 · 지불액 대비 +12.0% · 보유 84주 · 2020-01-02부터 2026-12-15까지 84개월')
  assert.ok(!/[살사][세라]|매수하/.test(c.DCA_NO_SHARE))
  for (const w of [...c.BANNED_WORDS, ...c.MARKETING_WORDS]) assert.ok(!c.DCA_NO_SHARE.includes(w), w)
})

test('시뮬레이션 결과 한 줄', async () => {
  const c = await import('./copy.js')
  const s = { final_krw: 15460300, return: 0.546, volatility: 0.1566, max_drawdown: -0.2362, applied: 21, checks: 42 }
  assert.equal(c.simLine(s), '마지막 평가액 15,460,300원 · 수익률 +54.6% · 실현 변동성 15.7% · 최대 낙폭 -23.6% · 조정안 반영 21/42회')
})

test('트리맵 위 느낌표 개수와 조정안 손실 변화', async () => {
  const { statusCountText, lossChangeText, checkPlaces } = await import('./copy.js')
  assert.equal(statusCountText(4), '점검할 곳 4개')
  assert.equal(statusCountText(0), '점검할 곳 없음')
  assert.match(lossChangeText(8081430, 6700000), / → .*\(−/)
  assert.match(lossChangeText(100, 200), /\(\+/)
  assert.ok(!lossChangeText(1, 2).includes('월간'), '용어는 화면의 Term이 붙인다')
  assert.match(lossChangeText(100, 100), /변화 없음/)
  const result = { warnings: [], assets: [{ name: '삼성전자', trend_down: { ema: false } }, { name: 'Apple', trend_down: null }] }
  assert.deepEqual([...checkPlaces(result, '중립형').assets.values()].flat(), [trendDownText(result.assets[0])])
  const all = [statusCountText(3), lossChangeText(1, 2), lossChangeText(2, 1)].join(' ')
  for (const w of [...BANNED_WORDS, ...MARKETING_WORDS]) assert.ok(!all.includes(w), w)
})

test('AI 뉴스 요약 출처 줄은 기사 수와 만든 시각(KST)을 적고 원문 확인을 권한다', async () => {
  const { newsSummarySourceText, NEWS_SUMMARY_LOADING, BANNED_WORDS } = await import('./copy.js')
  assert.equal(newsSummarySourceText({ count: 42, to: '2026-12-21T09:00:00+09:00' }), '기사 42건 기준 · 12/21 09시까지 24시간 · AI 요약, 원문을 확인하세요')
  assert.equal(NEWS_SUMMARY_LOADING, '요약 만드는 중…')
  for (const w of BANNED_WORDS) assert.ok(!newsSummarySourceText({ count: 1, to: '2026-12-21T09:00:00+09:00' }).includes(w))
})

test('AI 요약 근거 기사 목록 제목은 프롬프트에 넣은 기사 수를 적는다', async () => {
  const { aiSourcesLabel, BANNED_WORDS } = await import('./copy.js')
  assert.equal(aiSourcesLabel(9), '근거 기사 9건')
  for (const w of BANNED_WORDS) assert.ok(!aiSourcesLabel(1).includes(w))
})

test('AI 뉴스 요약이 없을 때는 칸을 남기고 까닭을 적는다', async () => {
  const { newsSummaryEmptyText, BANNED_WORDS } = await import('./copy.js')
  // 기준 건수는 서버가 준다(min_count). 피드의 '평소보다 많음'(01시 기준)과 헷갈리지 않게 지금 기준임을 밝힌다
  assert.equal(newsSummaryEmptyText({ reason: 'few_articles', count: 2, min_count: 7, to: '2026-12-21T14:00:00+09:00' }), '12/21 14시까지 24시간 기사가 2건이라 요약하지 않았습니다. 7건 이상이면 요약합니다.')
  assert.equal(newsSummaryEmptyText({ reason: 'daily_limit' }), '오늘 만들 수 있는 요약을 다 써서 요약하지 않았습니다. 다음 02시 뒤에 다시 만듭니다.')
  assert.equal(newsSummaryEmptyText({ reason: 'unavailable' }), '지금은 요약을 만들 수 없습니다. 아래 기사 원문을 확인하세요.')
  assert.equal(newsSummaryEmptyText(null), '지금은 요약을 만들 수 없습니다. 아래 기사 원문을 확인하세요.')
  for (const r of ['few_articles', 'daily_limit', 'unavailable']) {
    for (const w of BANNED_WORDS) assert.ok(!newsSummaryEmptyText({ reason: r, count: 0 }).includes(w))
  }
})

test('피드 AI 요약 칸은 늘 두고, 평소보다 기사가 많은 종목이 없으면 그렇다고 쓴다', async () => {
  const { FEED_AI_TITLE, FEED_AI_EMPTY, BANNED_WORDS } = await import('./copy.js')
  assert.equal(FEED_AI_TITLE, 'AI 뉴스 요약')
  assert.equal(FEED_AI_EMPTY, '기사가 평소보다 많은 내 종목이 없어 요약하지 않았습니다.')
  for (const w of BANNED_WORDS) assert.ok(!(FEED_AI_TITLE + FEED_AI_EMPTY).includes(w))
})

test('시장 브리핑은 그 시각까지 24시간 기사로 만들고, 없으면 까닭을 적는다', async () => {
  const { BRIEFING_TITLE, briefingEmptyText, briefingSourceText, BANNED_WORDS } = await import('./copy.js')
  const to = '2026-12-21T14:00:00+09:00'
  assert.equal(BRIEFING_TITLE, '시장 뉴스 브리핑')
  assert.equal(briefingSourceText({ count: 467, to }), '기사 467건 기준 · 12/21 14시까지 24시간 · AI 요약, 원문을 확인하세요')
  assert.equal(briefingSourceText({ count: 2980, to, capped: true }), '기사 2980건 기준 · 12/21 14시까지 최근 기사(24시간 중 일부) · AI 요약, 원문을 확인하세요')
  assert.equal(briefingEmptyText({ reason: 'few_articles', count: 12, min_count: 20, to }), '12/21 14시까지 24시간 기사가 12건이라 요약하지 않았습니다. 20건 이상이면 요약합니다.')
  assert.equal(briefingEmptyText({ reason: 'few_articles', count: 30, min_count: 20, to }), '많이 다뤄진 이야기가 없어 요약하지 않았습니다.')
  assert.match(briefingEmptyText({ reason: 'daily_limit' }), /다음 02시/)
  assert.equal(briefingEmptyText(null), '지금은 브리핑을 만들 수 없습니다.')
  const { summaryItems } = await import('./copy.js')
  assert.deepEqual(summaryItems('- 반도체 수출이 늘었다.\n\n• 은행 실적이 나왔다.\n3. 건설 수주가 이어졌다.'), ['반도체 수출이 늘었다.', '은행 실적이 나왔다.', '건설 수주가 이어졌다.'])
  assert.deepEqual(summaryItems('한 문단만 왔다.'), ['한 문단만 왔다.'])
  assert.deepEqual(summaryItems('2.5% 오른 반도체 수출\n**삼성전자** 실적\n* 별표 머리표'), ['2.5% 오른 반도체 수출', '**삼성전자** 실적', '별표 머리표'])
  assert.deepEqual(summaryItems(null), [])
  for (const t of [briefingSourceText({ count: 1, to }), briefingEmptyText({ reason: 'few_articles', count: 1, to }), briefingEmptyText(null)]) {
    for (const w of BANNED_WORDS) assert.ok(!t.includes(w), w)
  }
})

test('점검 항목은 붙을 자리별로 나뉜다', async () => {
  const { checkPlaces } = await import('./copy.js')
  const result = {
    sigma_p: 0.2, profile: { target_sigma: 0.14, asset_limit: 0.3, cluster_limit: 0.5 },
    allocation: {},
    warnings: [{ type: 'sigma_over_target' }, { type: 'allocation_off', group: 'bond', current: 0, applied: 0.3 },
      { type: 'asset_over_limit', market: 'kr', symbol: '005930' }, { type: 'cluster_over_limit', cluster_id: 'g-7' }],
    assets: [{ market: 'kr', symbol: '005930', name: '삼성전자', risk_share: 0.6, trend_down: { ema: false } },
      { cash_currency: 'USD', risk_share: 0.1, trend_down: undefined }],
    clusters: [{ cluster_id: 'g-7', name: '반도체', risk_share: 0.6 }],
  }
  const c = checkPlaces(result, '중립형')
  assert.equal(c.sigma.length, 1)
  assert.deepEqual([...c.groups.keys()], ['bond'])
  assert.deepEqual([...c.clusters.keys()], ['g-7'])
  assert.equal(c.assets.get('kr:005930').length, 2, '한도 초과와 하락 전환이 한 칸에 모인다')
})

test('종 단추 이름은 읽지 않은 개수를 싣는다(0이면 이름만)', async () => {
  const { bellLabel } = await import('./copy.js')
  assert.equal(bellLabel(0), '알림')
  assert.equal(bellLabel(3), '알림, 읽지 않음 3개')
})

// 종목 탭 통합(JMC-111)
import {
  BANNED_WORDS as BANNED, COMMENTARY_LOADING, COMMENTARY_TITLE, MINE_EMPTY, NOT_COMPUTED as NOT_COMPUTED_TEXT, OFF_MAP_TITLE, PANE_BACK, PANE_NARROW, PANE_WIDE,
  PICKED_CLUSTER_NOTE, SCOPES, STAR_LEGEND, STOCKS_TITLE, businessGist, commentaryEmptyText, commentarySourceText, dcaAnswerText, dcaAskText, factorsGist, formatKrwKo as krwKo, levelGist, offMapText,
} from './copy.js'

test('종목 탭 문구: 한 줄 요약과 AI 해설 까닭', () => {
  assert.equal(factorsGist({ s_vol: 86.4, s_drawdown: 82, s_liquidity: null, s_financial: 78 }), '변동 86 · 하락 82 · 유동성 없음 · 재무 78')
  assert.equal(factorsGist(null), NOT_COMPUTED_TEXT)
  assert.equal(levelGist({ per: 9.84, pbr: 1.26 }, false), 'PER 9.8배 · PBR 1.3배')
  assert.equal(levelGist({ per: null }, false), NOT_COMPUTED_TEXT)
  assert.equal(levelGist(null, true), 'ETF는 산출하지 않음')
  assert.equal(businessGist(null), NOT_COMPUTED_TEXT)
  assert.ok(businessGist({ op_income_yoy: 1.12 }).includes('+112.0%'))
  assert.equal(dcaAskText({ start: '2020-01', mode: 'amount', amount: 300000 }), `2020-01부터 매월 ${krwKo(300000)}씩 샀다면`)
  assert.equal(dcaAskText({ start: '2020-01', mode: 'share', amount: 300000 }), '2020-01부터 매월 1주씩 샀다면')
  assert.equal(dcaAnswerText({ final_krw: 45000000, paid_krw: 25200000, gain: 0.79 }), '평가액 45,000,000원 / 지불액 25,200,000원 (+79.0%)')
  assert.notEqual(commentaryEmptyText({ reason: 'no_score' }), commentaryEmptyText({ reason: 'unavailable' }))
  assert.equal(commentaryEmptyText(null), commentaryEmptyText({ reason: 'unavailable' }))
  assert.ok(commentarySourceText({ source: 'llm', as_of: '2026-12-19' }).includes('2026-12-19'))
  const all = [STOCKS_TITLE, PANE_WIDE, PANE_NARROW, PANE_BACK, MINE_EMPTY, PICKED_CLUSTER_NOTE, OFF_MAP_TITLE, STAR_LEGEND, COMMENTARY_TITLE, COMMENTARY_LOADING,
    ...SCOPES.map((s) => s.label), ...['sector', 'outside', 'no_clusters'].map((r) => offMapText(r)), offMapText('sector', true), commentaryEmptyText({ reason: 'no_score' }), commentaryEmptyText(null),
    commentarySourceText({ source: 'llm', as_of: '2026-12-19' }), commentarySourceText({ source: 'rule', as_of: '2026-12-19' })].join(' ')
  for (const w of BANNED) assert.ok(!all.includes(w), w)
})

test('AI 진단 요약·알림 띠·저장본 안내 문구', async () => {
  const { alertGoText, diagnosisEmptyText, diagnosisSourceText, olderAlertsText, savedBasisText } = await import('./copy.js')
  const d = { source: 'llm', as_of: { kr: '2026-12-19', us: '2026-12-18' } }
  assert.equal(diagnosisSourceText(d, false), '저장본 · 국내 2026-12-19 · 미국 2026-12-18 기준 · AI가 쓴 글이니 수치를 확인하세요')
  assert.ok(diagnosisSourceText(d, true).includes('저장하지 않은 변경은 들어 있지 않습니다'))
  assert.ok(!diagnosisSourceText({ ...d, source: 'rule' }, false).includes('AI가 쓴 글'))
  const reasons = ['empty', 'invalid_holdings', 'unavailable'].map(diagnosisEmptyText)
  assert.equal(new Set(reasons).size, 3)
  assert.equal(savedBasisText(2), '성과는 저장본 기준입니다. 저장하지 않은 변경 2건은 수익률·차트에 들어 있지 않습니다.')
  assert.equal(olderAlertsText(2, false), '지난 알림 2건 보기')
  assert.equal(olderAlertsText(2, true), '지난 알림 접기')
  assert.equal(alertGoText('urgent'), '트리맵에서 보기')
  assert.equal(alertGoText('checkup'), '조정안 보기')
  assert.equal(alertGoText('sentiment'), '조정안 보기')
  // 객체 인자를 받는 문장은 위쪽 전체 검사가 넘기므로 여기서 본다
  for (const w of BANNED) for (const s of [...reasons, diagnosisSourceText(d, true), diagnosisSourceText({ ...d, source: 'rule' }, true)]) assert.ok(!s.includes(w), `${w}: ${s}`)
})

test('shortMoney: 가장 큰 단위만 남기고 아래는 버린다', () => {
  assert.deepEqual([3000, 10_000, 1_378_998, 99_999_999, 123_000_000, 2_500_000_000_000].map((v) => shortMoney(v)), ['3,000', '1만', '137만', '9,999만', '1억', '2조'])
  assert.equal(shortMoney(0.5), '0')
})

test('numberParts: 숫자와 단위만 짚고 기간은 두며, 이어 붙이면 원문과 같다', async () => {
  const { numberParts } = await import('./copy.js')
  const nums = (t) => numberParts(t).filter((p) => p.num).map((p) => p.text)
  assert.deepEqual(nums('예상 변동성 23.4%로 목표보다 3.4%p 높고 최대 손실은 1억 2,345만 원입니다.'), ['23.4%', '3.4%p', '1억 2,345만 원'])
  assert.deepEqual(nums('최근 1개월·3년 동안 위험 점수 71점'), ['71점'])
  // 범위의 '-'를 부호로 굵게 하면 음수로 읽히고, '5건설사'는 건수가 아니다
  assert.deepEqual(nums('10-20% 범위에서 -2.5% 내렸고 5건설사가 공시 3건을 냈다'), ['20%', '-2.5%', '3건'])
  assert.deepEqual(nums('10%-20%, -5%~-3%'), ['10%', '20%', '-5%', '-3%'])
  for (const t of ['5종목이 -2.5% 내렸다', '숫자 없는 문장', '']) assert.equal(numberParts(t).map((p) => p.text).join(''), t)
  assert.deepEqual(numberParts(null), [])
})

test('secFormText: SEC 양식 코드를 짧게 풀고 모르는 코드·국내 공시는 풀지 않는다', async () => {
  const { secFormText } = await import('./copy.js')
  assert.equal(secFormText('us', '8-K 2.02,9.01'), '주요 사항 공시')
  assert.equal(secFormText('us', '10-K'), '연간 보고서')
  assert.equal(secFormText('us', 'NT 10-K'), '연간 보고서 제출 지연 통지')
  assert.equal(secFormText('us', 'DEF 14A'), null)
  assert.equal(secFormText('kr', '분기보고서 (2026.09)'), null)
  assert.equal(secFormText('us', null), null)
  const all = ['10-K', '10-Q', '8-K', '20-F', '40-F', '6-K', 'S-1', 'S-3', 'S-3ASR', 'F-1', 'F-3', '424B5', 'SC 13D', 'NT 10-K', 'NT 10-Q', '25-NSE'].map((f) => secFormText('us', f))
  assert.ok(all.every(Boolean))
  for (const w of BANNED_WORDS) assert.ok(!all.join(' ').includes(w), w)
})

test('clusterRowText: 업종이 같은 묶음은 시장과 종목으로 가르고, 업종 묶음 이름에는 시장을 붙인다', async () => {
  const { clusterRowText, groupLabel } = await import('./copy.js')
  const clusters = [
    { cluster_id: 'g-42', name: '반도체·전자 · 삼성전자, SK하이닉스' }, { cluster_id: 'us-sector-반도체·전자', name: '반도체·전자' },
    { cluster_id: 'asset-cash', name: null },
  ]
  const assets = [{ cluster_id: 'g-42', market: 'kr', symbol: '005930', name: '삼성전자' }, { cluster_id: 'us-sector-반도체·전자', market: 'us', symbol: 'AAPL', name: 'Apple Inc.' },
    { cluster_id: 'asset-cash', cash_currency: 'KRW' }]
  assert.deepEqual(clusters.map((c) => clusterRowText(c, clusters, assets)), [
    { name: '반도체·전자', note: '국내 · 삼성전자' }, { name: '반도체·전자', note: '미국 · Apple Inc.' }, { name: '현금', note: '' }])
  assert.equal(clusterRowText(clusters[0], [clusters[0]], assets).note, '삼성전자')
  assert.equal(groupLabel(clusters[1], clusters), '반도체·전자 (미국)')
})

test('riseNote: 현금으로 채워 변동성이 오를 때만 까닭을 쓴다', async () => {
  const { riseNote } = await import('./copy.js')
  const cash = { item: { cash_currency: 'KRW' }, krw: -12_000_000 }
  const etf = { item: { market: 'kr', symbol: '069500', name: 'KODEX 200' }, krw: 11_000_000 }
  const t = riseNote(0.1, 0.112, [cash, etf])
  assert.match(t, /12,000,000원으로 KODEX 200을 채워 예상 변동성이 1\.2%p 오릅니다/)
  for (const w of BANNED_WORDS) assert.ok(!t.includes(w), w)
  assert.equal(riseNote(0.112, 0.1, [cash, etf]), null)
  assert.equal(riseNote(0.1, 0.112, [etf]), null)
  // 종목을 바꾼 것이 까닭이고 현금은 자투리만 줄었다
  const sold = { item: { market: 'kr', symbol: '005930', name: '삼성전자' }, krw: -10_980_000 }
  assert.equal(riseNote(0.1, 0.112, [{ ...cash, krw: -20_000 }, sold, etf]), null)
})
