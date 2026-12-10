// 주 화면(명세서 5.3)의 편집 행과 계산 없는 도우미. 스토어·컴포넌트는 이 함수만 부르고 node --test로 검사한다
import { assetLabel, groupLabel } from './copy.js'

// 명세서 3.7: 입력 4구역은 저장하지 않고 종목 속성에서 만든다
export function zoneOf(item) {
  if (item.cash_currency) return 'cash'
  if (!item.is_etf) return 'stock'
  return item.asset_class === 'bond' ? 'bond' : 'etf'
}

export function assetKey(item) {
  return item.cash_currency ? `cash:${item.cash_currency}` : `${item.market}:${item.symbol}`
}

const blank = (v) => (v === null || v === undefined ? '' : v)

// GET /portfolio·CSV·검색 결과 항목을 편집 행으로 바꾼다. 입력칸 값이라 빈칸은 ''로 둔다
export function toRow(item) {
  const row = { key: assetKey(item), zone: zoneOf(item), quantity: blank(item.quantity) }
  if (item.cash_currency) return { ...row, cash_currency: item.cash_currency }
  const { market, symbol, name, currency, is_etf, asset_class } = item
  // 검색 결과의 DART 법인명 원문은 뒤에 공백이 붙어 온다
  return { ...row, market, symbol, name: name?.trim() || name, currency, is_etf, asset_class, avg_price: blank(item.avg_price), stop_price: blank(item.stop_price) }
}

export function toNumber(v) {
  if (v === null || v === undefined) return null
  const text = String(v).replaceAll(',', '').trim()
  if (text === '') return null
  const n = Number(text)
  // backend 검사(1e15 이하 유한수)와 같다
  return Number.isFinite(n) && n <= 1e15 ? n : null
}

// 수량: 0보다 큰 수만. 입력 중인 빈칸·'1e' 같은 값은 null
export function parseAmount(v) {
  const n = toNumber(v)
  return n !== null && n > 0 ? n : null
}

export function toHolding(row) {
  const quantity = parseAmount(row.quantity)
  if (quantity === null) return null
  return row.cash_currency ? { cash_currency: row.cash_currency, quantity } : { market: row.market, symbol: row.symbol, quantity }
}

// 수량을 못 읽는 행은 빼고 보낸다. 입력하는 동안 400이 쏟아지지 않게 한다.
// keys[i]는 holdings[i]의 행이다: 400의 fields.holdings[i]를 그 행에 되돌린다
export function evaluatePayload(rows) {
  const holdings = []
  const keys = []
  for (const r of rows) {
    const h = toHolding(r)
    if (h) {
      holdings.push(h)
      keys.push(r.key)
    }
  }
  return { holdings, keys }
}

// 단가: 빈칸은 null, 0 이상만. 못 읽으면 undefined
function price(v) {
  if (blank(v) === '') return null
  const n = toNumber(v)
  return n !== null && n >= 0 ? n : undefined
}

// 저장(PUT /portfolio) 본문. 못 읽는 칸이 하나라도 있으면 null(화면이 저장을 막는다)
export function savePayload(rows) {
  const out = []
  for (const r of rows) {
    const h = toHolding(r)
    if (!h) return null
    if (r.cash_currency) {
      out.push(h)
      continue
    }
    const avg = price(r.avg_price)
    const stop = price(r.stop_price)
    if (avg === undefined || stop === undefined) return null
    out.push({ ...h, avg_price: avg, stop_price: stop })
  }
  return out
}

function normalized(rows) {
  return rows
    .map((r) => [r.key, parseAmount(r.quantity), price(r.avg_price) ?? null, price(r.stop_price) ?? null, String(r.quantity)])
    .map(([key, q, a, s, raw]) => JSON.stringify([key, q ?? raw, a, s]))
    .sort()
}

// "저장하지 않은 변경" 판정. 행 순서와 '10'·10 차이는 보지 않는다
export function sameHoldings(a, b) {
  if (a.length !== b.length) return false
  const x = normalized(a)
  const y = normalized(b)
  return x.every((v, i) => v === y[i])
}

// 늦게 온 이전 응답을 버린다(명세서 5.3)
export function latest() {
  let n = 0
  return { next: () => ++n, isLatest: (t) => t === n }
}

export function debounce(fn, ms) {
  let timer = null
  const wrapped = (...args) => {
    clearTimeout(timer)
    timer = setTimeout(() => fn(...args), ms)
  }
  wrapped.cancel = () => clearTimeout(timer)
  return wrapped
}

// 명세서 5.3: 1.0이 중립색, 높을수록 붉게, 0.5~2.0에서 고정
export const NEUTRAL = '#e5e7eb'
export const HIGH = '#dc2626'
export const LOW = '#bfdbfe'

function mix(from, to, t) {
  const c = (hex, i) => parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16)
  return `#${[0, 1, 2].map((i) => Math.round(c(from, i) + (c(to, i) - c(from, i)) * t).toString(16).padStart(2, '0')).join('')}`
}

export function ratioColor(ratio) {
  const r = Math.min(2, Math.max(0.5, ratio))
  if (r >= 1) return r === 1 ? NEUTRAL : r === 2 ? HIGH : mix(NEUTRAL, HIGH, r - 1)
  return r === 0.5 ? LOW : mix(NEUTRAL, LOW, (1 - r) / 0.5)
}

const DARK_TEXT = '#1f2328'
const LIGHT_TEXT = '#ffffff'

function luminance(hex) {
  const lin = (i) => {
    const v = parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16) / 255
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * lin(0) + 0.7152 * lin(1) + 0.0722 * lin(2)
}

export function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

// 칸 배경과 글자색. WCAG AA(4.5:1)를 넘는 쪽 글자를 고르고, 중간 밝기라 둘 다 모자라면 배경을 조금씩 어둡게 해 흰 글자를 쓴다
export function cellColors(bg) {
  if (contrast(DARK_TEXT, bg) >= 4.5) return { bg, fg: DARK_TEXT }
  let c = bg
  while (contrast(LIGHT_TEXT, c) < 4.5) c = mix(c, '#000000', 0.05)
  return { bg: c, fg: LIGHT_TEXT }
}

// backend portfolio/csv_import.py가 읽는 형식(명세서 4.3)
export const CSV_TEMPLATE = 'market,symbol,quantity,avg_price\nkr,005930,10,70000\nus,AAPL,5,190\ncash,KRW,1000000,\n'

// 명세서 5.3의 6번 집중 진단 막대. 쏠림이 큰 묶음부터 보이게 위험 기여 내림차순
export function clusterBars(result, clusterLimit) {
  const sorted = [...result.clusters].sort((a, b) => b.risk_share - a.risk_share)
  return { names: sorted.map((c) => groupLabel(c, sorted)), weight: sorted.map((c) => c.weight), risk: sorted.map((c) => c.risk_share), limit: clusterLimit }
}

// 명세서 5.3의 7번 '편집 표에 반영': 수량만 바꾼다(단가·손절선은 그대로).
// 0주도 넣어 사용자가 보고 지우게 하고(4.3), 표에 없던 원화 현금·카드·기준 채권 ETF 행은 끝에 더한다.
// 새 행을 버리면 그만큼 줄인 원화 현금만 남아 총액이 사라진 채 from_proposal 스냅숏으로 저장된다
// 수량을 못 읽어 요청에서 빠진 행은 조정안에 없으므로 손대지 않는다
export function applyProposalRows(rows, assets) {
  const byKey = new Map(assets.map((a) => [assetKey(a), a]))
  const out = rows.map((r) => (byKey.has(r.key) ? { ...r, quantity: String(byKey.get(r.key).quantity_after) } : r))
  const present = new Set(rows.map((r) => r.key))
  for (const a of assets) {
    if (present.has(assetKey(a))) continue
    const { cash_currency, market, symbol, name, currency, is_etf, asset_class } = a
    out.push(toRow(cash_currency ? { cash_currency, quantity: String(a.quantity_after) }
      : { market, symbol, name, currency, is_etf, asset_class, quantity: String(a.quantity_after) }))
  }
  return out
}

// 설계 4.8 조정안 영수증: 나가는 돈(덜기)과 들어가는 돈(채우기)을 한 장에. 총액 고정이라 두 합계가 같다
// (달러 현금은 1·2단계가 건드리지 않고, 거래 단위 자투리는 원화 현금 행에 이미 들어 있다).
// excluded는 '빼고 다시 보기'로 뺀 종목 [{key, label, before, krw}]. 서버는 그 평가액을 원화 현금으로 바꾼 표로 계산해
// 응답에 그 행이 없으므로, 덜기에 0주 행으로 넣고 그 돈을 원화 현금 차이에 되돌려 더한다
export function receipt(proposal, excluded = []) {
  const cardKeys = new Set(proposal.cards.map(assetKey))
  const line = (a) => ({ key: assetKey(a), label: assetLabel(a), before: a.quantity_before, after: a.quantity_after, krw: Math.abs(a.diff_krw) })
  const take = excluded.map((x) => ({ ...x, krw: Math.round(x.krw), after: 0 }))
  const freed = take.reduce((t, x) => t + x.krw, 0)
  // 서버는 diff_krw를 행마다 반올림해 합이 몇 원 어긋날 수 있다. 원화 현금 행은 나머지 행의 차액으로 맞춰 두 합계를 같게 한다
  const othersDiff = proposal.assets.filter((a) => a.cash_currency !== 'KRW').reduce((t, a) => t + a.diff_krw, 0)
  const cards = []
  const grow = []
  let keepCash = 0
  for (const asset of proposal.assets) {
    const krwCash = asset.cash_currency === 'KRW'
    const a = krwCash ? { ...asset, diff_krw: freed - othersDiff } : asset
    if (a.diff_krw < 0) take.push(krwCash ? { ...line(a), label: '원화 현금에서' } : line(a))
    else if (a.diff_krw > 0) {
      if (krwCash) keepCash = a.diff_krw
      else (cardKeys.has(assetKey(a)) ? cards : grow).push(line(a))
    }
  }
  const sum = (xs) => xs.reduce((t, x) => t + x.krw, 0)
  return { take, cards, grow, keepCash, takeTotal: sum(take), fillTotal: sum(cards) + sum(grow) + keepCash }
}

// 명세서 3.6: 허용 폭 5%p, 정확히 5%p는 안. evaluate와 같은 1e-9 허용 오차
const BAND = 0.05
export function largestGap({ applied, current }) {
  let best = null
  for (const group of ['stock', 'bond', 'cash']) {
    const diff = current[group] - applied[group]
    if (Math.abs(diff) > BAND + 1e-9 && (!best || Math.abs(diff) > Math.abs(best.diff))) best = { group, diff }
  }
  return best
}

// 설계 4.4의 3 '빼고 다시 보기': 뺀 종목을 원화 현금으로 바꾼 보유 목록. 평가액은 지금 표로 계산한 evaluate 결과에서 읽는다
export function withoutExcluded(holdings, excludedKeys, assets) {
  if (!excludedKeys.length) return holdings
  const gone = new Set(excludedKeys)
  const freed = assets.filter((a) => gone.has(assetKey(a))).reduce((t, a) => t + a.value_krw, 0)
  const out = holdings.filter((h) => !gone.has(assetKey(h))).map((h) => ({ ...h }))
  const cash = out.find((h) => h.cash_currency === 'KRW')
  if (cash) cash.quantity += freed
  else out.push({ cash_currency: 'KRW', quantity: freed })
  return out
}
