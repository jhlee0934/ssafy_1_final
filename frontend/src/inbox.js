// 알림 내역 화면(명세서 5.2, JMC-69)의 종류 묶음과 '누르면 어디로'. 화면과 떼어 테스트한다
export const ALERT_TABS = [
  { key: 'all', label: '전체', types: null },
  { key: 'check', label: '점검·변화', types: ['checkup', 'urgent', 'sentiment'] },
  { key: 'price', label: '가격', types: ['surge', 'stoploss'] },
  { key: 'disclosure', label: '공시', types: ['disclosure'] },
]

export function inTab(alert, tabKey) {
  const types = ALERT_TABS.find((t) => t.key === tabKey)?.types
  return !types || types.includes(alert.type)
}

const PORTFOLIO_TYPES = new Set(['checkup', 'urgent', 'sentiment'])
const stockPath = (p) => (p?.market && p?.symbol ? `/stocks/${p.market}/${p.symbol}` : null)

// 필드가 빠진 알림(명세서 4.5와 다른 메시지)은 null을 돌려 화면이 읽음만 하고 엉뚱한 곳으로 가지 않게 한다.
// 거래정지 urgent도 market·symbol이 있지만 포트폴리오 알림이라 점검 카드로 보낸다
export function alertTarget({ type, payload: p }) {
  if (PORTFOLIO_TYPES.has(type)) return Number.isInteger(p?.portfolio_id) ? { kind: 'portfolio', id: p.portfolio_id } : null
  const path = stockPath(p)
  if (type === 'surge' || type === 'stoploss') return path ? { kind: 'stock', path } : null
  if (type === 'disclosure') {
    if (typeof p?.url === 'string' && p.url.startsWith('http')) return { kind: 'url', url: p.url, path }
    return path ? { kind: 'stock', path } : null
  }
  return null
}

// 주 화면이 이미 다른 포트폴리오를 보이는 중이면 주소가 같아 화면이 새로 뜨지 않는다. 그때는 표를 그 자리에서 다시 받아야 한다:
// 대상 id만 바꾸면 표는 앞 포트폴리오인 채 저장이 새 포트폴리오를 덮어쓴다. 주소 글자('/portfolio/'도 같은 화면)가 아니라 경로 이름으로 가린다
export const switchesInPlace = (routeName, targetId, currentId) => routeName === 'portfolio' && targetId !== currentId

// 포트폴리오 탭의 알림 띠(명세서 5.3): 지금 고른 포트폴리오의 알림만. 위에는 읽지 않은 가장 새 것 하나, 나머지는 접힌 목록.
// 누르면 읽음이 되므로 방금 누른 알림(pickedId)은 위에 남겨, 누른 순간 줄이 사라지거나 다른 알림으로 바뀌지 않게 한다
export function stripAlerts(items, portfolioId, pickedId = null) {
  const mine = portfolioId == null ? [] : items.filter((a) => PORTFOLIO_TYPES.has(a.type) && a.payload?.portfolio_id === portfolioId)
  const top = mine.find((a) => a.id === pickedId) ?? mine.find((a) => !a.read_at) ?? null
  return { top, older: mine.filter((a) => a !== top) }
}
