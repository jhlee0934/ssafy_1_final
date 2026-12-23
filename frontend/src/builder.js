// 처음 구성(시드머니 → 비중 → 종목 담기 → 비교)의 계산. 스토어(stores/builder.js)는 이 함수만 부르고 node --test로 검사한다

// 기본으로 담아 두는 채권. 조정안의 기준 채권 ETF(backend risk/profiles.py BOND_ETF)와 같은 두 종목이다
export const BOND_CHOICES = [
  { market: 'kr', symbol: '114260' },
  { market: 'us', symbol: 'AGG' },
]
export const SEED_MIN = 100_000
// 1조 원. 서버 수량 상한(1e15)보다 훨씬 작게 두어 합계가 넘치지 않는다
export const SEED_MAX = 1_000_000_000_000

const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi)

export function budgets(seedKrw, ratios) {
  const stock = Math.round((seedKrw * ratios.stock) / 100)
  const bond = Math.round((seedKrw * ratios.bond) / 100)
  // 반올림 차이는 현금이 받아 세 몫의 합이 늘 시드머니와 같다
  return { stock, bond, cash: seedKrw - stock - bond }
}

// 추가 투자(명세서 5.3): 가진 자산에 새로 담은 것을 더한다. 같은 자산이면 한 줄로 합쳐야 저장·평가가 중복으로 막히지 않는다
export function addTo(held, items) {
  const out = new Map(held.map((h) => [h.key, h]))
  for (const i of items) {
    const h = out.get(i.key)
    out.set(i.key, h ? { ...h, quantity: h.quantity + i.quantity } : i)
  }
  return [...out.values()]
}

export const amountOf = (items) => items.reduce((t, i) => t + i.price_krw * i.quantity, 0)

// 경계를 pct(왼쪽·위 끝에서 잰 %) 자리로 옮긴 비율. edge 'stock'은 주식|채권, 'cash'는 채권|현금 경계다.
// 담은 주식 금액 아래로는 줄지 않는다(minStock). blocked면 화면이 그 이유를 알린다
export function moveEdge(ratios, edge, pct, minStock = 0) {
  const at = Math.round(pct)
  if (edge === 'stock') {
    const max = 100 - ratios.cash
    const lo = Math.min(minStock, max)
    const stock = clamp(at, lo, max)
    return { ratios: { stock, bond: max - stock, cash: ratios.cash }, blocked: lo > 0 && at < lo }
  }
  const pos = clamp(at, ratios.stock, 100)
  return { ratios: { stock: ratios.stock, bond: pos - ratios.stock, cash: 100 - pos }, blocked: false }
}

// 주식에 need %가 필요하면 모자란 만큼 현금 몫을 주식으로 옮긴다. 채권 몫은 건드리지 않는다
export function stretchStock(ratios, need) {
  const stock = clamp(need, ratios.stock, 100 - ratios.bond)
  return { stock, bond: ratios.bond, cash: 100 - ratios.bond - stock }
}

// 담은 종목에 예산을 같은 금액씩 나눈 정수 주 수(cart 순서). 한 주가 몫보다 비싼 종목은 한 주만 두고 남은 돈을 다시 나눈다.
// 남은 자투리로는 비싼 종목부터 한 주씩 더한다. 한 주씩 살 돈도 모자라면 null
export function evenSplit(cart, budget) {
  if (!cart.length || cart.reduce((t, i) => t + i.price_krw, 0) > budget) return null
  const q = new Map()
  let rest = [...cart]
  let left = budget
  for (;;) {
    const share = left / rest.length
    const dear = rest.filter((i) => i.price_krw > share)
    if (!dear.length) break
    for (const i of dear) { q.set(i.key, 1); left -= i.price_krw }
    rest = rest.filter((i) => !q.has(i.key))
    if (!rest.length) break
  }
  const share = rest.length ? left / rest.length : 0
  for (const i of rest) {
    const n = Math.floor(share / i.price_krw)
    q.set(i.key, n)
    left -= n * i.price_krw
  }
  for (const i of [...cart].sort((a, b) => b.price_krw - a.price_krw)) {
    if (i.price_krw <= left) { q.set(i.key, q.get(i.key) + 1); left -= i.price_krw }
  }
  return cart.map((i) => q.get(i.key))
}

// 담은 금액을 예산까지 비례로 줄인 정수 주 수. 한 주씩만 남겨도 넘으면 null
export function shrinkTo(cart, budget) {
  const q = cart.map((i) => i.quantity)
  for (;;) {
    const over = cart.reduce((t, i, n) => t + i.price_krw * q[n], 0) - budget
    if (over <= 0) return q
    const movable = cart.reduce((t, i, n) => t + (q[n] > 1 ? i.price_krw * q[n] : 0), 0)
    if (!movable) return null
    const rate = Math.max(0, (movable - over) / movable)
    // over > 0이면 rate < 1이라 1보다 큰 수량은 매번 줄어든다(끝나지 않는 일이 없다)
    cart.forEach((i, n) => { if (q[n] > 1) q[n] = Math.max(1, Math.floor(q[n] * rate)) })
  }
}

// 자동 채우기: 조정안이 새로 넣은 종목(items: price_krw·weight)에 남은 예산을 그 비중대로 나눈 정수 주 수.
// 조정안 금액을 그대로 쓰지 않는 까닭: 조정안은 시장 심리로 옮긴 비율을 쓰고 비율이 허용 폭 안이면 덜 채워, 주식 예산과 금액이 다르다
export function fillQuantities(items, budget) {
  const sum = items.reduce((t, i) => t + i.weight, 0)
  if (!sum) return items.map(() => 0)
  const q = items.map((i) => Math.floor((budget * i.weight) / sum / i.price_krw))
  let left = budget - items.reduce((t, i, n) => t + i.price_krw * q[n], 0)
  // 자투리는 제 몫에서 가장 모자란 종목부터 한 주씩
  const short = (n) => (budget * items[n].weight) / sum - items[n].price_krw * q[n]
  for (const n of items.map((_, k) => k).sort((a, b) => short(b) - short(a))) {
    if (items[n].price_krw <= left) { q[n] += 1; left -= items[n].price_krw }
  }
  return q
}

// 입력하는 동안 천 단위 쉼표를 붙인다. 글자가 섞이면 고칠 수 있게 그대로 두고 오류로 알린다
export function formatSeed(text) {
  const digits = text.replace(/[,\s]/g, '')
  return /^\d{1,15}$/.test(digits) ? Number(digits).toLocaleString('ko-KR') : text
}

// 시드머니 입력칸: 쉼표를 뺀 정수. 범위 밖이면 null
export function parseSeed(text, min = SEED_MIN) {
  const digits = String(text ?? '').replace(/[,\s원]/g, '')
  if (!/^\d+$/.test(digits)) return null
  const n = Number(digits)
  return n >= min && n <= SEED_MAX ? n : null
}
