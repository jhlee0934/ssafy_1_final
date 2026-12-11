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

// 미국 종목명은 Nasdaq 목록 그대로 'Apple Inc. - Common Stock'처럼 증권 종류가 붙어 있다(절반 가까이 40자 초과).
// 화면에서만 회사명으로 줄이고, 같은 회사의 여러 종류(GOOG·GOOGL)는 '(A)'처럼 남겨 가른다
const SHARE_KIND = /\b(Stock|Shares?|ADS|Units?|Warrants?|Rights?|Fund|Interests?)\b/i
const SHARE_TAIL = /\s+(?:New\s+)?(?:Class ([A-Z])\s+)?(?:Common Stock|Ordinary Shares?|Common Shares?|American Deposit[ao]ry Shares?)$/i

export function shortName(name, market) {
  // DART 법인명은 '(주)케이씨텍', '주식회사 탑엔지니어링'처럼 회사 형태가 붙어 온다
  if (name && market === 'kr') return name.replace(/^\s*(\(주\)|주식회사)\s*|\s*(\(주\)|주식회사)\s*$/g, '').trim() || name
  if (!name || market !== 'us') return name
  let base = name
  let cls = null
  const dash = name.lastIndexOf(' - ')
  if (dash > 0 && SHARE_KIND.test(name.slice(dash + 3))) {
    base = name.slice(0, dash)
    // Liberty Media(FWONA·FWONK)처럼 Class 대신 Series로 가르는 회사도 있다
    cls = name.slice(dash + 3).match(/\b(?:Class|Series) ([A-Z])\b/)?.[1] ?? null
  } else {
    const m = name.match(SHARE_TAIL)
    if (m) {
      base = name.slice(0, m.index)
      cls = m[1] ?? null
    }
  }
  base = base.trim()
  if (!base) return name
  return cls ? `${base} (${cls})` : base
}

// 명세서 5.2: 목록은 표 머리를 눌러 정렬한다. 키는 GET /instruments의 sort 값
export const SORT_COLUMNS = [
  { key: 'score', label: '종목 위험 점수' },
  { key: 'value', label: '거래대금' },
  { key: 'attention', label: '관심도' },
]

// 2차 개편: 목록은 거래대금 높은 순으로 연다(많이 거래되는 종목부터). API 기본값은 score라 요청에 늘 sort를 싣는다
export const DEFAULT_SORT = 'value'

// 기본값(거래대금·desc)은 undefined로 돌려 주소에서 뺀다. 다른 머리로 옮기면 높은 순부터 본다
export function nextSort(current, key) {
  const order = current.sort === key && current.order === 'desc' ? 'asc' : 'desc'
  // 거래대금 낮은 순은 sort를 주소에 남긴다: sort 없이 order만 있는 주소는 예전(기본 정렬이 위험 점수이던 때) 링크다
  return { sort: key === DEFAULT_SORT && order === 'desc' ? undefined : key, order: order === 'desc' ? undefined : order }
}

// 주소의 정렬 열. 기본 정렬이 위험 점수에서 거래대금으로 바뀌기 전의 '?order=asc' 링크는 위험 점수 순으로 연다
export const sortOf = (query) => query.sort || (query.order ? 'score' : DEFAULT_SORT)

// 명세서 4.3: /news는 뉴스 검색 서버가 꺼지면 503이다. 뉴스 카드만 이 문장을 쓰고 다른 카드는 그대로 둔다
export function newsError(status) {
  return status === 503 ? '뉴스 검색 서버에 연결할 수 없습니다.' : '뉴스를 불러오지 못했습니다.'
}

const LIST_KEYS = ['market', 'sector', 'grade', 'sort', 'order', 'page']

export function listParams(query) {
  const p = new URLSearchParams()
  const q = { ...query, sort: sortOf(query) }
  for (const k of LIST_KEYS) if (q[k] !== undefined && q[k] !== null && q[k] !== '') p.set(k, q[k])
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
