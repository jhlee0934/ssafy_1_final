// 추천 근거 문장(명세서 3.9, 5.5, 설계 6.4). 문장은 이 파일 한 곳에서 관리한다.
// 따옴표 인용은 원문을 확인한 것만 넣는다. 확인하지 못한 말은 '○○는 이런 모습을 △△로 보았습니다'처럼 풀어 쓴다

const TAIL = '과거 경향이며 앞으로도 그렇다는 뜻은 아닙니다.'

// pipelines/spark/recommend_score.py SITUATIONS와 같은 순서(rationale.test.js가 맞춰 본다)
export const SITUATION_KEYS = ['ma_aligned', 'ma_breakout', 'ma_breakout_volume', 'ma_breakdown', 'momentum_12_1_high',
  'earnings_growth']

// 명세서 3.9: 하락 전환만 그날 EMA로 판단했는지에 따라 문장이 갈린다. 거래량 동반 돌파는 늘 EMA라 갈리지 않는다
export const FACTS = {
  ma_aligned: '최근 5일·20일·60일·120일 평균 가격이 짧은 기간부터 차례로 높게 놓여 있습니다.',
  ma_breakout: '최근 10거래일 안에 최근 60일 평균 가격 위로 올라섰습니다.',
  // 거래량이 늘어난 날은 배치가 EMA60으로 판정한다(명세서 3.9). 단순 60일 평균 아래에 있을 수도 있어 그렇게 쓰지 않는다
  ma_breakout_volume: '최근 10거래일 안에 최근 가격에 무게를 더 둔 60일 평균 가격 위로 올라섰습니다. 최근 20일 거래량은 평소(60일 평균)의 1.5배 이상입니다.',
  ma_breakdown: {
    sma: '최근 10거래일 안에 최근 60일 평균 가격 아래로 내려섰습니다.',
    ema: '최근 10거래일 안에 최근 가격에 무게를 더 둔 60일 평균 가격 아래로 내려섰습니다.',
  },
  momentum_12_1_high: '최근 1년 주가 상승률(마지막 한 달 제외)이 같은 시장 종목 가운데 높은 편입니다.',
  earnings_growth: '최근 4개 분기 영업이익이 1년 전보다 늘었고, 늘어난 폭이 매출에 비해 큰 편입니다.',
}

const GRANVILLE = { who: 'Joseph Granville', year: 1963,
  info: `Joseph Granville(1963), Granville's New Key to Stock Market Profits. ${TAIL}` }
const WEINSTEIN = { theory: '와인스타인의 단계 분석', who: 'Stan Weinstein', year: 1988,
  info: `Stan Weinstein(1988), Secrets for Profiting in Bull and Bear Markets. ${TAIL}` }
const ONEIL = { theory: 'CAN SLIM', who: "William O'Neil", year: 1988,
  info: `William O'Neil(1988), How to Make Money in Stocks. ${TAIL}` }

export const THEORIES = [
  { key: 'ma_aligned', theory: '추세 추종', who: 'Brock·Lakonishok·LeBaron', year: 1992,
    text: '짧은 평균이 긴 평균 위에 놓인 모습을 추세 추종에서는 오름세가 이어지는 모습으로 봅니다.',
    info: `Brock·Lakonishok·LeBaron(1992), Journal of Finance. ${TAIL}` },
  { key: 'ma_aligned', ...WEINSTEIN,
    text: "와인스타인은 오르는 평균 가격선 위에서 주가가 움직이는 때를 '상승 단계'로 보았습니다." },
  { key: 'ma_breakout', theory: '그랜빌의 법칙', ...GRANVILLE,
    text: "그랜빌은 평균 가격선이 평평해지거나 오르기 시작할 때 주가가 그 위로 올라서는 모습을 '상승 추세가 시작되는 모습'으로 보았습니다." },
  // 골든크로스(짧은 평균과 긴 평균의 교차)는 이 판정(종가와 60일 평균)과 다른 일이라 쓰지 않는다(JMC-57 리뷰)
  { key: 'ma_breakout', theory: '이동평균 규칙', who: 'Brock·Lakonishok·LeBaron', year: 1992,
    text: '브록 등은 주가가 평균 가격선 위로 올라선 뒤의 수익률이 아래에 있을 때보다 높았던 경향을 다우지수 약 90년 자료에서 확인했습니다.',
    info: `Brock·Lakonishok·LeBaron(1992), Journal of Finance. ${TAIL}` },
  { key: 'ma_breakout_volume', ...WEINSTEIN,
    text: "와인스타인은 거래량이 늘면서 오르는 평균 가격선 위로 올라서는 모습을 '상승 단계가 시작되는 모습'으로 보았습니다." },
  { key: 'ma_breakout_volume', ...ONEIL,
    text: '오닐은 평소보다 크게 늘어난 거래량을 동반하며 가격대를 넘어서는 모습을 중요하게 보았습니다.' },
  { key: 'ma_breakout_volume', theory: 'OBV', ...GRANVILLE,
    text: '그랜빌은 거래량이 가격보다 먼저 움직인다고 보았습니다.' },
  { key: 'ma_breakdown', theory: '그랜빌의 법칙', ...GRANVILLE,
    text: "그랜빌은 평균 가격선이 꺾일 때 주가가 그 아래로 내려서는 모습을 '하락 추세가 시작되는 모습'으로 보았습니다." },
  { key: 'ma_breakdown', ...WEINSTEIN,
    text: "와인스타인은 이런 모습을 '하락 단계에 들어서는 모습'으로 보았습니다." },
  { key: 'momentum_12_1_high', theory: '모멘텀', who: 'Jegadeesh·Titman', year: 1993,
    text: '제가디시와 티트먼은 지난 3~12개월 많이 오른 종목이 이후 몇 달 동안 상대적으로 강한 경향을 미국 주식에서 확인했습니다.',
    info: `Jegadeesh·Titman(1993), Journal of Finance. ${TAIL}` },
  { key: 'momentum_12_1_high', theory: '4요인 모형', who: 'Mark Carhart', year: 1997,
    text: '카하트는 이 경향을 하나의 요인으로 넣어 펀드 성과의 차이를 설명했습니다.',
    info: `Mark Carhart(1997), Journal of Finance. ${TAIL}` },
  { key: 'momentum_12_1_high', theory: '모든 곳의 가치와 모멘텀', who: 'Asness·Moskowitz·Pedersen', year: 2013,
    text: '애스니스 등은 이 경향이 여러 나라 주식과 다른 자산에서도 나타난다고 보고했습니다.',
    info: `Asness·Moskowitz·Pedersen(2013), Journal of Finance. ${TAIL}` },
  // 계획의 '좋게 나온 뒤'는 판정어 '좋'에 걸려 '예상을 웃돈 뒤'로 풀었다
  { key: 'earnings_growth', theory: '실적 발표 후 주가 표류', who: 'Bernard·Thomas', year: 1989,
    text: '버나드와 토머스는 실적이 예상을 웃돈 뒤 주가가 한동안 같은 방향으로 움직이는 경향을 확인했습니다.',
    info: `Bernard·Thomas(1989), Journal of Accounting Research. ${TAIL}` },
  { key: 'earnings_growth', theory: '수익성 프리미엄', who: 'Robert Novy-Marx', year: 2013,
    text: '노비마크스는 수익성이 높은 기업의 주가가 긴 기간 상대적으로 강했다고 보고했습니다.',
    info: `Robert Novy-Marx(2013), Journal of Financial Economics. ${TAIL}` },
  { key: 'earnings_growth', ...ONEIL,
    text: '오닐은 최근 분기 이익이 크게 늘어나는 기업을 먼저 살펴보라고 했습니다.' },
]

export function factText(key, { ema }) {
  const f = FACTS[key]
  if (!f) return null
  return typeof f === 'string' ? f : f[ema ? 'ema' : 'sma']
}

// 설계 6.4: 종목·날짜로 정한 순서라 새로고침해도 같은 이론이 나오고, 추천 날짜가 바뀌면 바뀔 수 있다
export function theoryFor(key, seed) {
  const list = THEORIES.filter((t) => t.key === key)
  if (!list.length) return null
  let h = 0
  for (const ch of seed) h = (h * 31 + ch.charCodeAt(0)) >>> 0
  const { key: _, ...rest } = list[h % list.length]
  return rest
}
