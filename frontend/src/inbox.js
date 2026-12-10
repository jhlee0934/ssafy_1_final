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
