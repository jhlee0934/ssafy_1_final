// 종목 목록·대시보드(명세서 5.2·5.4)의 계산 없는 도우미. 뷰는 이 함수만 부르고 node --test로 검사한다

// pipelines/collect/sector_map.csv의 업종. 업종 목록 API를 따로 두지 않는다(분류표가 바뀌면 함께 고친다)
export const SECTORS = ['산업재', '소재·화학', '헬스케어', '반도체·전자', 'IT·소프트웨어', '경기소비재', '자동차·운송장비',
  '통신·미디어', '금융', '필수소비재', '건설', '운송', '부동산', '유틸리티', '에너지']

// 명세서 5.4 "경기순환 업종 안내"를 붙일 업종. 이익이 경기에 따라 크게 오르내리는 업종이다
export const CYCLICAL_SECTORS = new Set(['소재·화학', '반도체·전자', '에너지', '자동차·운송장비', '건설', '운송', '경기소비재'])

// 명세서 3.2의 네 갈래
export const BRANCHES = [
  { key: 's_vol', label: '가격 변동' },
  { key: 's_drawdown', label: '하락' },
  { key: 's_liquidity', label: '유동성' },
  { key: 's_financial', label: '재무' },
]

const LIST_KEYS = ['market', 'sector', 'grade', 'sort', 'order', 'page']

export function listParams(query) {
  const p = new URLSearchParams()
  for (const k of LIST_KEYS) if (query[k] !== undefined && query[k] !== null && query[k] !== '') p.set(k, query[k])
  return p
}

// 명세서 5.4: 희석성 공시 페널티는 s_event가 아니라 '총점 − 네 갈래 평균'으로 밝힌다(총점은 100에서 잘린다)
export function penaltyPoints(score) {
  if (!score) return null
  const vals = BRANCHES.map((b) => score[b.key]).filter((v) => v !== null && v !== undefined)
  if (!vals.length) return null
  const diff = score.total - vals.reduce((s, v) => s + v, 0) / vals.length
  return diff > 0.05 ? diff : null
}

// ma200_days는 일봉 행 수다. 한 달을 21거래일로 본다
export function trendMonths(days) {
  return days < 21 ? { n: days, unit: '거래일' } : { n: Math.floor(days / 21), unit: '개월' }
}

// 명세서 4.3: 현재가는 점수 기준일 이하 최신 종가다. /prices는 기준일 뒤 일봉도 줄 수 있어 기준일에서 자른다
export function lastCloseDate(prices, asOf) {
  if (!Array.isArray(prices)) return null
  return prices.findLast((x) => x.close !== null && x.date <= asOf)?.date ?? null
}

// 없는 쪽(필터를 바꿔 결과가 줄었을 때)과 숫자가 아닌 쪽 번호는 DRF가 404를 주므로 첫 쪽으로 보낸다
export function listError(status, query) {
  if (status === 404 && query.page !== undefined) return { firstPage: true }
  if (status === 503) return { message: '위험 점수 배치 결과가 아직 없습니다.' }
  if (status === 400) return { message: '목록 조건이 올바르지 않습니다.' }
  return { message: null }
}
