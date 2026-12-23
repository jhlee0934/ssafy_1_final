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

export const KRW_CASH = 'cash:KRW'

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

// 수량이 정확히 0인 행을 뺀다('이대로 저장'). 못 읽는 칸은 그대로 두어 오류로 보이게 한다
export function withoutZeroRows(rows) {
  return rows.filter((r) => toNumber(r.quantity) !== 0)
}

// 조정안(POST /portfolio/proposal)을 트리맵이 그리는 평가 결과 모양으로 바꾼다(명세서 5.3의 4번 '조정안 보기').
// 넓이는 weight_after × 지금 총액이다. diff_krw를 지금 평가액에 더하면, 위험 종목을 뺀 조정안은 서버가 뺀 금액을
// 원화 현금으로 바꾼 뒤를 출발로 잡아 현금 칸이 그만큼 작아진다(리뷰 2026-12-22). 0주가 된 행은 빼고,
// 조정안 행에 없는 점수·변동성·군집은 지금 평가 행에서, 새로 붙인 카드는 카드에서 읽는다
export function proposalView(proposal, result) {
  const now = new Map(result.assets.map((a) => [assetKey(a), a]))
  const cards = new Map((proposal.cards ?? []).map((c) => [assetKey(c), c]))
  const assets = proposal.assets.filter((x) => x.quantity_after > 0).map((x) => {
    const k = assetKey(x)
    const a = now.get(k) ?? {}
    const card = cards.get(k)
    return {
      ...x, score: a.score ?? card?.score ?? null, sigma: a.sigma ?? null, cluster_id: a.cluster_id ?? card?.cluster_id ?? null,
      value_krw: x.weight_after * result.total_krw, quantity: x.quantity_after, weight: x.weight_after, proposal: x,
    }
  })
  return { assets, allocation: proposal.allocation, clusters: result.clusters }
}

// 조정안 트리맵에서 끌어 바꾼 수량(edits: 키 → 수량, 0이면 뺌)을 조정안에 얹는다. 차액은 원화 현금이 받아 총액이 그대로다.
// 늘 서버의 조정안에서 다시 세므로 여러 번 끌어도 반올림이 쌓이지 않는다. 1주 값은 반올림된 비중 대신 지금 평가액에서,
// 새로 붙는 종목은 산 금액에서 읽는다
export function editProposal(proposal, edits, result) {
  const now = new Map(result.assets.map((a) => [assetKey(a), a]))
  const allocation = { ...proposal.allocation, after: { ...proposal.allocation.after } }
  let freed = 0
  const assets = proposal.assets.map((x) => {
    const q = edits[assetKey(x)]
    if (q === undefined || !(x.quantity_after > 0)) return x
    const a = now.get(assetKey(x))
    const unit = a?.quantity > 0 ? a.value_krw / a.quantity : x.diff_krw / x.quantity_after
    const krw = (q - x.quantity_after) * unit
    freed -= krw
    allocation.after[assetGroup(x)] += krw / result.total_krw
    return { ...x, quantity_after: q, weight_after: Math.max(0, x.weight_after + krw / result.total_krw), diff_krw: Math.round((q - x.quantity_before) * unit) }
  })
  allocation.after.cash += freed / result.total_krw
  const at = assets.findIndex((x) => assetKey(x) === KRW_CASH)
  const cash = at < 0 ? { cash_currency: 'KRW', currency: 'KRW', asset_class: 'cash', weight_before: 0, weight_after: 0, quantity_before: 0, quantity_after: 0, diff_krw: 0 } : assets[at]
  const left = Math.max(0, Math.round(cash.quantity_after + freed))
  assets.splice(at < 0 ? assets.length : at, 1, { ...cash, quantity_after: left, weight_after: Math.max(0, cash.weight_after + freed / result.total_krw), diff_krw: cash.diff_krw + left - cash.quantity_after })
  const by = new Map(assets.map((x) => [assetKey(x), x]))
  const cards = proposal.cards.map((c) => (edits[assetKey(c)] === undefined ? c : { ...c, quantity: edits[assetKey(c)], amount_krw: by.get(assetKey(c)).diff_krw }))
  return { ...proposal, assets, allocation, cards }
}

// 조정안 트리맵(proposalView 결과)의 칸마다 끌어 늘릴 수 있는 가장 많은 주 수: 조정안에 남은 원화 현금까지
export function proposalMax(assets) {
  const cash = assets.find((a) => assetKey(a) === KRW_CASH)?.quantity ?? 0
  return Object.fromEntries(assets.filter((a) => !a.cash_currency).map((a) => [assetKey(a), Math.floor(a.quantity + (cash * a.quantity) / a.value_krw)]))
}

// 명세서 4.3: 가장 큰 위험 기여는 자산과 묶음의 위험 기여 중 가장 큰 값이다(조정안 응답 before·after와 같은 뜻)
export const metricsOf = (r) => ({
  sigma_p: r.sigma_p, monthly_avg_loss_krw: r.monthly_avg_loss_krw,
  max_risk_share: Math.max(0, ...r.assets.map((a) => a.risk_share), ...r.clusters.map((c) => c.risk_share)),
})

// 트리맵 위 숫자는 판에 그린 느낌표 개수다(명세서 5.3의 4번). 항목 수로 세면 한 칸에 둘이 붙거나 느낌표를 못 그리는
// 작은 칸이 있을 때 눈으로 센 개수와 어긋난다(사용자 피드백 2026-12-21)
export const cellHasMark = (cell, n) => n > 0 && cell.w >= 28 && cell.h >= 22
export function markCount(cells, frames, itemsOf) {
  return cells.filter((c) => cellHasMark(c, itemsOf(c).length)).length + frames.filter((f) => f.marks.length).length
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

// 단가 칸 비교값: 빈칸은 null, 못 읽는 값('abc', '-5')은 원문. 못 읽는 값도 '바뀜'으로 봐야 나가기 확인이 뜬다
const priceKey = (v) => {
  const n = price(v)
  return n === undefined ? String(v) : n
}

function normalized(rows) {
  return rows
    .map((r) => [r.key, parseAmount(r.quantity), priceKey(r.avg_price), priceKey(r.stop_price), String(r.quantity)])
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

// 서랍의 '저장값 → 지금값'(명세서 5.3 1번). 바뀜 판정은 sameHoldings와 같은 정규화로 해 '10'과 '10.0'을 같게 본다
const EDIT_FIELDS = { quantity: (v) => parseAmount(v) ?? String(v), avg_price: priceKey, stop_price: priceKey }
export function rowChanges(rows, saved) {
  const before = new Map(saved.map((r) => [r.key, r]))
  const now = new Set(rows.map((r) => r.key))
  const added = new Set()
  const fields = {}
  for (const r of rows) {
    const s = before.get(r.key)
    if (!s) {
      added.add(r.key)
      continue
    }
    const diff = Object.entries(EDIT_FIELDS).filter(([f, norm]) => f in s && norm(r[f]) !== norm(s[f])).map(([f]) => f)
    if (diff.length) fields[r.key] = Object.fromEntries(diff.map((f) => [f, s[f]]))
  }
  return { added, fields, removed: saved.filter((r) => !now.has(r.key)) }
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

// 두 색을 t만큼 섞는다
export function mix(from, to, t) {
  const c = (hex, i) => parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16)
  return `#${[0, 1, 2].map((i) => Math.round(c(from, i) + (c(to, i) - c(from, i)) * t).toString(16).padStart(2, '0')).join('')}`
}

// backend portfolio/csv_import.py가 읽는 형식(명세서 4.3)
const CSV_HEAD = 'market,symbol,quantity,avg_price\n'
export const CSV_TEMPLATE = `${CSV_HEAD}kr,005930,10,70000\nus,AAPL,5,190\ncash,KRW,1000000,\n`

// 지금 표를 같은 형식으로 쓴다(그대로 다시 올릴 수 있다). 수량을 못 읽는 행은 올릴 때 오류가 되므로 빼고, 남는 행이 없으면 null
export function portfolioCsv(rows) {
  const lines = rows.filter((r) => parseAmount(r.quantity) !== null).map((r) => (r.cash_currency
    ? `cash,${r.cash_currency},${parseAmount(r.quantity)},`
    : `${r.market},${r.symbol},${parseAmount(r.quantity)},${toNumber(r.avg_price) ?? ''}`))
  return lines.length ? `${CSV_HEAD}${lines.join('\n')}\n` : null
}

// 명세서 5.3의 6번 집중 진단 막대. 쏠림이 큰 묶음부터 보이게 위험 기여 내림차순
// 명세서 3.6: 시장 전체 지수 ETF 묶음은 묶음 한도를 보지 않는다(서버 경고도 내지 않는다)
export const INDEX_GROUP = 'asset-index'

export function clusterBars(result, clusterLimit) {
  const sorted = [...result.clusters].sort((a, b) => b.risk_share - a.risk_share)
  return { ids: sorted.map((c) => c.cluster_id), names: sorted.map((c) => groupLabel(c, sorted)), weight: sorted.map((c) => c.weight), risk: sorted.map((c) => c.risk_share), exempt: sorted.map((c) => c.cluster_id === INDEX_GROUP), limit: clusterLimit }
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

// 추가 투자(명세서 5.3)를 시작할 때 고정하는 보유: 편집 표의 행(단가·손절선)에 평가 결과의 원화 한 주 값·등급을 붙인다.
// 재계산이 실패하거나 아직이면 옛 결과가 남는다. 결과에 없는 종목은 저장에서 사라지므로 null이고, 한 주 값은 결과의 수량으로 나눈다
export function heldAssets(rows, result) {
  const by = new Map(result.assets.map((a) => [assetKey(a), a]))
  // 원화 현금은 칸을 줄이며 방금 생긴 행일 수 있고 값을 결과에서 읽지 않아도 된다
  if (!by.has(KRW_CASH)) by.set(KRW_CASH, { quantity: 1, value_krw: 1 })
  if (rows.some((r) => !by.has(r.key) || !(toNumber(r.quantity) > 0))) return null
  return rows.map((r) => {
    const a = by.get(r.key)
    return { ...r, quantity: toNumber(r.quantity), price_krw: a.value_krw / a.quantity, score: a.score, sigma: a.sigma, cluster_id: a.cluster_id }
  })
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

// 보유 종목 트리맵 칸 배치(squarified, Bruls 외 2000). 값이 큰 것부터 짧은 변을 따라 한 줄씩 채우되,
// 칸을 하나 더 넣어 가장 길쭉한 칸의 비율이 나빠지면 줄을 닫는다. 값이 0 이하인 항목은 그리지 않는다(위험 기여는 음수일 수 있다)
// plan(Map)을 주면 처음 부를 때의 줄 나눔을 id로 적어 두고 다음부터 그대로 쓴다: 칸을 끄는 동안 다시 정렬하면 잡은 변이 손에서 달아난다
export function squarify(items, width, height, plan = null, id = '') {
  const list = items.filter((i) => i.value > 0).sort((a, b) => b.value - a.value)
  const held = plan?.get(id)
  const total = list.reduce((t, i) => t + i.value, 0)
  const out = []
  if (!total || width <= 0 || height <= 0) return out
  let rest = list.map((i) => ({ key: i.key, area: (i.value / total) * width * height }))
  let [x, y, w, h] = [0, 0, width, height]
  const worst = (row, side) => {
    const sum = row.reduce((t, r) => t + r.area, 0)
    const areas = row.map((r) => r.area)
    return Math.max((side * side * Math.max(...areas)) / (sum * sum), (sum * sum) / (side * side * Math.min(...areas)))
  }
  const rows = []
  const put = (row, upright) => {
    const sum = row.reduce((t, r) => t + r.area, 0)
    if (upright) {
      const cw = sum / h
      let cy = y
      for (const r of row) { out.push({ key: r.key, x, y: cy, w: cw, h: r.area / cw }); cy += r.area / cw }
      x += cw; w -= cw
    } else {
      const rh = sum / w
      let cx = x
      for (const r of row) { out.push({ key: r.key, x: cx, y, w: r.area / rh, h: rh }); cx += r.area / rh }
      y += rh; h -= rh
    }
    rows.push({ keys: row.map((r) => r.key), upright })
  }
  if (held) {
    const by = new Map(rest.map((r) => [r.key, r]))
    for (const r of held) {
      const row = r.keys.filter((k) => by.has(k)).map((k) => by.get(k))
      row.forEach((c) => by.delete(c.key))
      if (row.length) put(row, r.upright)
    }
    // 끄는 동안 새로 생긴 칸(줄인 만큼 다시 생긴 빈 칸)은 마지막 줄에 둔다
    if (by.size) put([...by.values()], w >= h)
    return out
  }
  while (rest.length) {
    const side = Math.min(w, h)
    let n = 1
    while (n < rest.length && worst(rest.slice(0, n + 1), side) <= worst(rest.slice(0, n), side)) n++
    put(rest.slice(0, n), w >= h)
    rest = rest.slice(n)
  }
  plan?.set(id, rows)
  return out
}

// 군집으로 묶은 트리맵(사용자 요청 2026-12-11). 먼저 묶음 합계로 큰 칸을 나누고, 칸마다 위에 이름 띠(head)를 두고
// pad만큼 안쪽에 그 묶음의 종목을 다시 squarify한다. 띠를 둘 만큼 높지 않은 묶음은 띠 없이 채운다
// 묶음 칸 안에서 종목 칸이 들어갈 자리. 띠(head)는 칸이 넉넉할 때만 둔다.
// 안쪽 여백을 두면 칸이 남지 않을 만큼 작은 묶음은 여백 없이 채운다(종목이 말없이 사라지지 않게)
// side면 띠를 위에 둘 만큼 높지 않은 칸은 왼쪽에 세로로 두고, 폭도 모자라면 위에 글자 없는 얇은 띠(SLIM)를 둔다
const SLIM = 6
function frameInner(f, pad, head, { minW = 64, minCell = 28, side = false } = {}) {
  if (side && f.h < head + minCell && f.h - 2 * pad >= 6 && f.w >= head + minCell) {
    return { head: false, side: true, x: f.x + head, y: f.y + pad, w: f.w - head - pad, h: f.h - 2 * pad }
  }
  const withHead = f.h >= head + minCell && f.w >= minW
  const slim = side && !withHead && f.w - 2 * pad >= 6 && f.h - SLIM - pad >= 6
  const strip = withHead ? head : slim ? SLIM : pad
  const room = f.w - 2 * pad >= 6 && f.h - strip - pad >= 6
  const [left, top] = room ? [pad, strip] : [0, 0]
  return { head: withHead && room, slim, x: f.x + left, y: f.y + top, w: room ? f.w - 2 * pad : f.w, h: room ? f.h - top - pad : f.h }
}
const shift = (list, box, extra) => list.map((c) => ({ ...c, x: box.x + c.x, y: box.y + c.y, ...extra }))

export function nestedSquarify(groups, width, height, { pad = 3, head = 20, strip = {}, plan = null, id = '' } = {}) {
  const sums = groups.map((g) => ({ key: g.id, value: g.items.reduce((t, i) => t + Math.max(0, i.value), 0) }))
  const byId = new Map(groups.map((g) => [g.id, g]))
  const frames = []
  const cells = []
  for (const f of squarify(sums, width, height, plan, id)) {
    const inner = frameInner(f, pad, head, strip)
    frames.push({ ...f, head: inner.head, side: !!inner.side, slim: !!inner.slim })
    cells.push(...shift(squarify(byId.get(f.key).items, inner.w, inner.h, plan, `${id}/${f.key}`), inner, { group: f.key }))
  }
  return { frames, cells }
}

// 백엔드 risk/allocation.py의 asset_group과 같은 규칙: ETF는 안에 든 자산으로 세고, 원자재·그 밖은 주식처럼 센다
export function assetGroup(a) {
  if (a.cash_currency || a.asset_class === 'cash') return 'cash'
  return a.asset_class === 'bond' ? 'bond' : 'stock'
}

export const ASSET_GROUPS = ['stock', 'bond', 'cash']

// 자산군 트리맵(사용자 피드백 2026-12-21). 바깥 칸(주식·채권·현금, 늘 셋 다)을 지금 비율(넓이 값의 합)대로 한 방향(dir 'row' 좌우, 'col' 위아래)으로만 나눈다.
// 지금 0인 자산군은 thin 길이의 좁은 칸으로 남기고(이름·0%·느낌표 자리), 나머지가 남은 길이를 비율대로 나눈다.
// 0이 아닌 자산군은 least보다 짧아지지 않는다.
// 종목이 하나도 없으면 기준 비율(target)대로 나누고, 그것도 없으면 똑같이 나눈다. goal은 같은 판을 기준 비율(target)로 나눈 칸이다(느낌표를 올리면 가상 상자로 보인다).
// 주식 칸은 종목이 생기면 '주식'·'ETF' 하위 칸(stock-stock·stock-etf, 있는 쪽만)으로 감싼다.
// byCluster면 '주식' 하위 칸 안을 다시 군집(item.cluster)별 칸(level 3)으로 묶는다(사용자 피드백 2026-12-21, ETF 칸은 그대로).
// budget({ ratios(정수 %), unallocatedStockKrw })은 처음 구성(명세서 5.3)이다: 바깥 칸을 담은 금액이 아니라 정한 비율로 나누고,
// 아직 담지 않은 주식 몫을 주식 칸 안의 빈 칸(SLOT_KEY)으로 남긴다. 하위 칸은 두지 않는다. edges는 끌 수 있는 두 경계의 자리다.
// empty: 저장된 포트폴리오에서 주식을 줄여 생긴 빈 칸(원). 주식 칸 끝에 띠로 떼어 끄는 동안 다른 칸의 줄 나눔이 흔들리지 않는다.
// 세로로 좁은 바깥 칸(TIGHT 폭)은 이름과 비율이 한 줄에 안 들어가 띠를 높여(tightHead) 두 줄로 쓴다(tight)
// items: { key, value, group: 'stock'|'bond'|'cash', etf: boolean, cluster }, target: { stock, bond, cash } 0~1. frames의 level은 바깥 1, 하위 2, 군집 3
export const SLOT_KEY = 'slot:stock-empty'
const TIGHT = { min: 40, max: 92, height: 120 }
export function assetSlice(items, target, width, height, { dir = 'row', thin = 8, least = 0, pad = 3, subPad = pad, head = 20, tightHead = 58, byCluster = false, budget = null, plan = null, empty = 0 } = {}) {
  const row = dir === 'row'
  const along = row ? width : height
  const rect = (start, len) => (row ? { x: start, y: 0, w: len, h: height } : { x: 0, y: start, w: width, h: len })
  // 몫(share)대로 판을 나눈 칸들. 몫이 0인 자산군은 thin 길이
  const slice = (share) => {
    const sum = ASSET_GROUPS.reduce((t, g) => t + share(g), 0)
    const empty = ASSET_GROUPS.filter((g) => !(share(g) > 0))
    // 0은 아니어도 아주 작은 자산군(칸을 끌고 남은 현금 몇천 원)은 비율대로면 0px에 가까워 이름·단추가 경계를 벗어난다.
    // least 길이를 먼저 떼고 나머지가 남은 길이를 나눈다. 떼고 나면 새로 작아지는 자산군이 있을 수 있어 늘지 않을 때까지 되풀이한다
    const small = new Set()
    const free = () => ASSET_GROUPS.filter((g) => !empty.includes(g) && !small.has(g))
    let rest = along - empty.length * thin
    let pool = sum
    for (;;) {
      const next = free().filter((g) => (share(g) / pool) * rest < least)
      if (!next.length || next.length === free().length) break
      for (const g of next) { small.add(g); rest -= least; pool -= share(g) }
    }
    let at = 0
    return ASSET_GROUPS.map((g) => {
      const len = empty.includes(g) ? thin : small.has(g) ? least : (share(g) / pool) * rest
      const r = { key: g, share: share(g) / (sum || 1), thin: empty.includes(g), ...rect(at, len) }
      at += len
      return r
    })
  }
  const sums = Object.fromEntries(ASSET_GROUPS.map((g) => [g, items.filter((i) => i.group === g).reduce((t, i) => t + Math.max(0, i.value), 0)]))
  const filled = sums.stock
  sums.stock += empty
  const total = ASSET_GROUPS.reduce((t, g) => t + sums[g], 0)
  const goal = slice((g) => Math.max(0, target?.[g] ?? 0))
  const hasTarget = ASSET_GROUPS.some((g) => target?.[g] > 0)
  const now = budget ? slice((g) => budget.ratios[g]) : slice((g) => (total > 0 ? sums[g] : hasTarget ? Math.max(0, target[g] ?? 0) : 1))
  const frames = []
  const cells = []
  for (const f of now) {
    const g = f.key
    const tight = row && !f.thin && f.w >= TIGHT.min && f.w < TIGHT.max && f.h >= TIGHT.height
    let inner = tight ? frameInner(f, pad, tightHead, { minW: TIGHT.min }) : frameInner(f, pad, head)
    frames.push({ ...f, head: inner.head && !tight, tight, level: 1 })
    const mine = items.filter((i) => i.group === g)
    if (budget && g === 'stock' && budget.unallocatedStockKrw > 0) mine.push({ key: SLOT_KEY, value: budget.unallocatedStockKrw })
    if (budget || g !== 'stock' || !(sums.stock > 0)) {
      cells.push(...shift(squarify(mine, inner.w, inner.h, plan, g), inner, { group: g }))
      continue
    }
    if (empty > 0) {
      const share = empty / sums.stock
      const wide = inner.w >= inner.h
      const [w, h] = wide ? [inner.w * share, inner.h] : [inner.w, inner.h * share]
      cells.push({ key: SLOT_KEY, group: g, x: inner.x + inner.w - w, y: inner.y + inner.h - h, w, h })
      if (!(filled > 0)) continue
      inner = { ...inner, w: wide ? inner.w - w : inner.w, h: wide ? inner.h : inner.h - h }
    }
    const subs = [['stock-stock', false], ['stock-etf', true]]
      .map(([id, etf]) => ({ id, items: mine.filter((i) => !!i.etf === etf) }))
      .filter((s2) => s2.items.some((i) => i.value > 0))
    const nested = nestedSquarify(subs, inner.w, inner.h, { pad: subPad, head, plan, id: g })
    frames.push(...shift(nested.frames, inner, { level: 2 }))
    for (const sub of nested.frames) {
      const mineSub = nested.cells.filter((c) => c.group === sub.key)
      if (!byCluster || sub.key !== 'stock-stock') {
        cells.push(...shift(mineSub, inner))
        continue
      }
      const box = frameInner(sub, subPad, head)
      const stocks = subs.find((x) => x.id === sub.key).items
      const ids = [...new Set(stocks.map((i) => i.cluster))]
      // 군집은 띠가 묶였다는 유일한 표시라 이름이 다 들어가지 않는 좁은 칸에도 둔다. 없으면 이웃 묶음의 종목으로 보인다(사용자 피드백 2026-12-23)
      const groups = nestedSquarify(ids.map((id) => ({ id, items: stocks.filter((i) => i.cluster === id) })), box.w, box.h, { pad: subPad, head, strip: { minW: 8, minCell: 14, side: true }, plan, id: 'cluster' })
      frames.push(...shift(shift(groups.frames, box, { level: 3 }), inner))
      cells.push(...shift(shift(groups.cells, box), inner))
    }
  }
  const [a, b, c] = now.map((f) => (row ? { at: f.x, len: f.w } : { at: f.y, len: f.h }))
  const edges = budget ? [{ key: 'stock', at: a.at + a.len }, { key: 'cash', at: Math.min(b.at + b.len, c.at) }] : []
  return { frames, cells, goal, edges }
}

// 트리맵 칸 끌기(설계 2026-12-23-treemap-resize): 잡은 변의 길이가 target(px)에 가장 가까운 정수 수량.
// sizeAt(q)는 줄 나눔을 고정한 배치에서 그 수량일 때의 변 길이라 수량이 늘면 줄지 않는다.
// 판을 끝까지 채운 변처럼 수량을 바꿔도 거의 안 변하는 길이에서는 답이 한없이 튀므로, 넓이 변화를 끈 비율의 1~3제곱 안으로 묶는다
export function resizeQuantity({ sizeAt, size, target, from, max }) {
  const rate = Math.max(target, 1) / size
  const [a, b] = [from * rate, from * rate ** 3].sort((x, y) => x - y)
  const top = Math.max(1, Math.floor(max))
  const lo = Math.min(top, Math.max(1, Math.round(a)))
  const hi = Math.min(top, Math.max(1, Math.round(b)))
  let [l, r] = [lo, hi]
  while (l < r) {
    const mid = Math.floor((l + r) / 2)
    if (sizeAt(mid) < target) l = mid + 1
    else r = mid
  }
  return l > lo && target - sizeAt(l - 1) < sizeAt(l) - target ? l - 1 : l
}

// 손가락이 닿은 자리(칸 왼쪽 위에서 px, py)에서 끌 변. 손끝은 마우스보다 넓어 변에서 24px까지 받되, 작은 칸에도 가운데(버리기)가 남게 한 변의 1/3을 넘지 않는다.
// any: 버릴 수 없는 칸(현금)은 가운데가 할 일이 없어 어디를 잡아도 가장 가까운 변이다
export function nearGrip({ w, h }, px, py, grips, any = false) {
  const gap = { left: px, right: w - px, top: py, bottom: h - py }
  const near = grips.filter((g) => any || gap[g.side] <= Math.min(24, (g.axis === 'w' ? w : h) / 3))
  return near.sort((a, b) => gap[a.side] - gap[b.side])[0] ?? null
}

// 끄는 손(target)에 맞는 수량과 막힘 여부. unit: 한 번에 옮길 주 수.
// 1주보다 적게 가진 종목(미국 소수점 주식)도 줄이다 늘거나, 현금 없이 1주로 올라가지 않는다
export function dragQuantity({ sizeAt, size, target, from, max, unit = 1 }) {
  const grow = target > size
  const top = Math.max(from, Math.floor(max))
  let q = resizeQuantity({ sizeAt, size, target, from, max })
  if (unit > 1 && q > 1 && q < top) q = Math.max(1, Math.round(from) + Math.round((q - from) / unit) * unit)
  q = grow ? Math.min(top, Math.max(from, q)) : Math.min(from, q)
  return { quantity: q, blocked: grow && q >= top }
}

// 한 종목의 수량을 바꿨을 때 트리맵이 그릴 값(스토어를 바꾸지 않고 변 길이를 재려고 쓴다). 돈의 규칙은 스토어의 resize와 같다:
// 저장된 포트폴리오는 주식을 줄인 돈이 빈 칸(empty)으로 가고 늘릴 때는 빈 칸을 먼저 쓴 뒤 현금을 쓴다. 처음 구성은 빈 칸을 먼저 쓰고 모자라면 주식 비율이 현금 비율에서 늘어난다
// moved: 지금까지 주식과 현금이 주고받은 합(스토어의 stockMoved)
export function resizePreview(items, budget, { key, price, from, moved = 0, empty = 0 }, quantity) {
  const cost = (quantity - from) * price
  const next = items.map((i) => (i.key === key ? { ...i, value: quantity * price } : i))
  if (budget) {
    const seed = budget.amounts.stock + budget.amounts.bond + budget.amounts.cash
    const over = Math.max(0, cost - budget.unallocatedStockKrw)
    // 이미 주식 몫보다 많이 담았으면 줄여도 넘친 만큼은 빈 칸이 생기지 않는다
    const spare = budget.unallocatedStockKrw - Math.max(0, items.reduce((t, i) => t + (i.group === 'stock' ? i.value : 0), 0) - budget.amounts.stock)
    const stock = Math.min(budget.ratios.stock + (over / seed) * 100, 100 - budget.ratios.bond)
    const ratios = { stock, bond: budget.ratios.bond, cash: 100 - budget.ratios.bond - stock }
    return { items: next, budget: { ...budget, ratios, unallocatedStockKrw: Math.max(0, spare - cost) } }
  }
  const cash = next.find((i) => i.key === KRW_CASH)
  const row = Math.max(0, (cash?.value ?? 0) + empty - cost)
  const stock = items.find((i) => i.key === key)?.group === 'stock'
  const rest = Math.min(Math.max(0, stock ? moved - cost : moved), row)
  if (!cash) return { items: [...next, { key: KRW_CASH, value: row - rest, group: 'cash', etf: false, cluster: 'etc' }], budget, empty: rest }
  return { items: next.map((i) => (i === cash ? { ...i, value: row - rest } : i)), budget, empty: rest }
}

// 현금 칸 끌기의 한 칸(원). 총액의 1/10000~1/1000이 되는 10의 거듭제곱이라 끄는 동안 부드럽고 금액은 둥글게 떨어진다
export const cashStep = (total) => 10 ** Math.max(0, Math.floor(Math.log10(total / 1000)))

// 현금 칸의 변을 d(px)만큼 옮긴 손에 맞는 금액. 총액은 그대로이고 주식의 빈 칸과만 주고받는다(사용자 결정 2026-12-23):
// 빈 칸을 다 받은 금액(max)보다 넓어지지 않고, 칸이 사라져 되돌릴 손잡이가 없어지지 않게 한 칸은 남긴다
export function cashDrag({ from, max, total, along, step }, d) {
  const q = Math.round((from + (d / along) * total) / step) * step
  if (d < 0) return { quantity: Math.min(from, Math.max(Math.min(step, from), q)), blocked: false }
  return { quantity: Math.min(max, Math.max(from, q)), blocked: q > max }
}

// 저장본과 지금 표에서 수량이 다른(더했거나 뺀 것 포함) 행의 키
export function editedKeys(saved, rows) {
  const q = (list) => new Map(list.map((r) => [r.key, parseAmount(r.quantity)]))
  const [a, b] = [q(saved), q(rows)]
  return [...new Set([...a.keys(), ...b.keys()])].filter((k) => a.get(k) !== b.get(k))
}

// 트리맵 아래 '바뀐 값': 저장본 평가와 지금 평가의 지표, 고친 자산의 수량·비중·위험 기여
const CHANGE_METRICS = [['total_krw', 'krw'], ['monthly_avg_loss_krw', 'krw'], ['sigma_p', 'pct'], ['diversification', 'pct'], ['effective_n', 'num']]
export function changeRows(before, after, keys, saved, rows) {
  const out = CHANGE_METRICS.map(([k, kind]) => ({ key: k, metric: k, kind, before: before[k], after: after[k] }))
  const find = (r, key) => r.assets.find((a) => assetKey(a) === key)
  const qty = (list, key) => parseAmount(list.find((r) => r.key === key)?.quantity) ?? 0
  for (const key of keys) {
    const [a, b] = [find(before, key), find(after, key)]
    const base = b ?? a ?? rows.find((r) => r.key === key) ?? saved.find((r) => r.key === key)
    const name = assetLabel(base)
    const unit = base.cash_currency === 'KRW' ? 'krw' : base.cash_currency ? 'usd' : 'qty'
    out.push({ key: `${key}:q`, name, metric: 'quantity', kind: unit, before: qty(saved, key), after: qty(rows, key) })
    out.push({ key: `${key}:w`, name, metric: 'weight', kind: 'pct', before: a?.weight ?? 0, after: b?.weight ?? 0 })
    out.push({ key: `${key}:r`, name, metric: 'risk_share', kind: 'pct', before: a?.risk_share ?? 0, after: b?.risk_share ?? 0 })
  }
  return out
}

// 트리맵 판 높이. room은 넓은 화면에서 채울 남은 창 높이이고, 없으면(null) 폭에 맞춘다.
// 좁은 판은 자산군을 위아래로 나눠 칸마다 높이가 모자라므로 높인다
// 처음 구성의 진단(명세서 5.3): 내 구성(before: 정수 주 { key, quantity, price_krw })과 조정안(after: 조정안 응답 assets) 사이를
// alpha(0~1)만큼 옮긴 구성. 정수 주로 맞추고 남거나 모자란 돈은 원화 현금이 받아 총액이 늘 totalKrw다
export function blendProposalRows(before, after, alpha, totalKrw) {
  const next = new Map(after.map((a) => [assetKey(a), a]))
  const own = before.filter((r) => !r.cash_currency)
  const mine = new Set(own.map((r) => r.key))
  const rows = own.map((r) => ({ ...r, from: r.quantity, to: next.get(r.key)?.quantity_after ?? r.quantity }))
  for (const [key, a] of next) {
    if (a.cash_currency || mine.has(key) || !(a.quantity_after > 0)) continue
    const { market, symbol, name, currency, is_etf, asset_class } = a
    rows.push({ key, market, symbol, name, currency, is_etf, asset_class, price_krw: a.diff_krw / a.quantity_after, from: 0, to: a.quantity_after })
  }
  for (const r of rows) r.quantity = Math.round(r.from + (r.to - r.from) * alpha)
  const spent = () => rows.reduce((t, r) => t + r.price_krw * r.quantity, 0)
  // 여러 종목이 함께 올림되면 돈이 모자랄 수 있다. 비싼 것부터 한 주씩 되돌린다(내 구성의 수량 아래로는 가지 않아 반드시 끝난다)
  const byPrice = [...rows].sort((a, b) => b.price_krw - a.price_krw)
  while (Math.round(spent()) > totalKrw) {
    const r = byPrice.find((x) => x.quantity > Math.min(x.from, x.to))
    if (!r) break
    r.quantity -= 1
  }
  const cash = Math.max(0, totalKrw - Math.round(spent()))
  const kept = rows.filter((r) => r.quantity > 0).map(({ from, to, ...r }) => r)
  return cash > 0 ? [...kept, { key: 'cash:KRW', cash_currency: 'KRW', quantity: cash }] : kept
}

// 두 구성 사이에 바뀐 자산: { key, item, before, after(수량), krw }. 현금은 수량이 곧 금액이다
export function rowMoves(before, after) {
  const [a, b] = [new Map(before.map((r) => [r.key, r])), new Map(after.map((r) => [r.key, r]))]
  return [...new Set([...a.keys(), ...b.keys()])].map((key) => {
    const item = b.get(key) ?? a.get(key)
    const [q0, q1] = [a.get(key)?.quantity ?? 0, b.get(key)?.quantity ?? 0]
    return { key, item, before: q0, after: q1, krw: Math.round((q1 - q0) * (item.cash_currency ? 1 : item.price_krw)) }
  }).filter((m) => m.before !== m.after)
}

export function mapHeight(width, room) {
  if (width < 480) return 480
  if (room != null) return Math.max(420, Math.round(room))
  return Math.round(Math.min(380, Math.max(260, width * 0.54)))
}

// 남은 창 높이를 채우는 트리맵에서 칸 창(정보·수량 입력, 높이 약 220px)의 자리. 판 아래 끝이 곧 창 아래 끝이라
// 칸 아래에 자리가 없으면 창 밖으로 잘린다. 그때는 칸 위에, 위에도 없으면 칸 안에 둔다.
// 판 높이를 다 쓰는 칸(현금)에서 안쪽 아래에 붙이면 칸 이름에서 멀리 떨어져 보여, 이름과 금액 두 줄 바로 아래에 붙인다
const UNDER_NAME = 56
export function popPlace(c, height, need = 220) {
  if (height - c.y - c.h >= need) return { top: c.y + c.h }
  if (c.y >= need) return { bottom: height - c.y }
  return c.h >= UNDER_NAME + need ? { top: c.y + UNDER_NAME } : { bottom: height - c.y - c.h }
}
