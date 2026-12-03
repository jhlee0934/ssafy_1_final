import test from 'node:test'
import assert from 'node:assert/strict'
import {
  DISCLAIMER, FALLBACK_NOTE, GRADE_NAMES, GROUP_NAMES, PROFILES, SAFE_HIGH_VOL_NOTE, assetLabel, formatDiff, formatKrw,
  formatPct, gradeName, gradeOf, groupName, monthlyLossText, warningText,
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
})

test('문구에 판정어가 없다', () => {
  const all = [DISCLAIMER, FALLBACK_NOTE, SAFE_HIGH_VOL_NOTE, monthlyLossText(1), ...Object.values(GROUP_NAMES), ...WARNINGS, ...GRADE_NAMES, ...Object.values(GLOSSARY).map((g) => g.desc), ...PROFILES.map((p) => p.desc)].join(' ')
  // 명세서 5.5와 CLAUDE.md '지켜야 할 규칙'의 판정어
  for (const w of ['좋', '나쁘', '안전', '싸', '비싸', '사라', '팔아라', '매수', '매도', '저평가', '고평가']) assert.ok(!all.includes(w), w)
})

test('투자성향 3개와 목표 변동성(명세서 3.6)', () => {
  assert.deepEqual(PROFILES.map((p) => p.value), ['stable', 'neutral', 'aggressive'])
  assert.deepEqual(PROFILES.map((p) => p.target), [0.08, 0.14, 0.22])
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
    '포트폴리오 위험도 15.2%가 중립형 기준 14.0%를 넘습니다',
    "'삼성전자' 한 자산이 전체 위험의 42.0%를 만듭니다(기준 30.0%)",
    "'달러 현금' 한 자산이 전체 위험의 35.0%를 만듭니다(기준 30.0%)",
    "'반도체' 묶음이 전체 위험의 58.0%를 만듭니다(기준 50.0%)",
  ])
})

test('묶음·자산 이름', () => {
  assert.equal(groupName({ cluster_id: 'asset-bond', name: null }), '채권')
  assert.equal(groupName({ cluster_id: 'kr-sector-반도체', name: '반도체' }), '반도체')
  assert.equal(assetLabel({ cash_currency: 'KRW' }), '원화 현금')
  assert.equal(assetLabel({ market: 'kr', symbol: '005930', name: '삼성전자' }), '삼성전자')
  assert.equal(assetLabel({ market: 'us', symbol: 'AAPL', name: null }), 'AAPL')
})

test('예상 월 손실 문장과 차이 표시', () => {
  assert.equal(monthlyLossText(122000), '95% 확률로 한 달 손실 122,000원 이내')
  assert.deepEqual(formatDiff(1500, 'krw'), { arrow: '▲', text: '1,500원' })
  assert.deepEqual(formatDiff(-0.012, 'pct'), { arrow: '▼', text: '1.2%p' })
  assert.deepEqual(formatDiff(0.25, 'num'), { arrow: '▲', text: '0.25' })
  assert.deepEqual(formatDiff(0, 'krw'), { arrow: '', text: '' })
  assert.deepEqual(formatDiff(0.0001, 'pct'), { arrow: '', text: '' })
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
  for (const w of ['좋', '나쁘', '안전', '싸', '비싸', '사라', '팔아라', '매수', '매도', '저평가', '고평가']) assert.ok(!all.includes(w), w)
})

test('점수 표시와 등급은 배치(risk_score.py grade_of)처럼 소수 여섯째 자리 반올림 뒤 내림', async () => {
  const c = await import('./copy.js')
  assert.equal(gradeOf(39.9999999), 3)
  assert.equal(c.displayScore(39.9999999), 40)
  assert.equal(c.displayScore(39.6), 39)
  assert.equal(gradeOf(39.6), 2)
})
