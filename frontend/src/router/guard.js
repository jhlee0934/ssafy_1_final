// 라우터 가드의 판단만 따로 둔다. 스토어·라우터 없이 node --test로 시험하기 위해서다
import { dcaFromQuery } from '../performance.js'

export function resolveRoute(to, user) {
  // 명세서 5.2: 로그인·가입(guestOnly)을 뺀 모든 화면은 로그인해야 본다. 경로마다 표시를 달지 않아 새 화면이 빠질 일이 없다
  if (!to.meta.guestOnly && !user) return { path: '/login', query: { next: to.fullPath } }
  // 로그인한 사용자가 로그인·가입 화면에 오면 주 화면으로 보낸다
  if (to.meta.guestOnly && user) return { path: '/portfolio' }
  return true
}

// 로그인 뒤 ?next=로 돌아갈 곳. '//evil.com'·'/\evil.com'은 브라우저가 다른 사이트로 해석하므로 막는다
export function safeNext(next) {
  if (typeof next !== 'string' || !next.startsWith('/') || next.startsWith('//') || next.startsWith('/\\')) {
    return '/portfolio'
  }
  return next
}

// 옛 주소(명세서 5.2): 종목 묶음 화면은 종목 탭이 되었다. 고른 묶음(?c=)은 그대로 넘긴다
export const clustersRedirect = (to) => ({ path: '/stocks', query: to.query })

// 포트폴리오 탭의 두 보기(트리맵·성과). 라우트를 둘로 나누면 토글할 때 화면이 새로 만들어져 저장하지 않은 편집이 사라진다
export const PORTFOLIO_PATH = '/portfolio/:view(performance)?'

// 옛 주소: 성과 화면의 '매월 샀다면' 탭(?tab=dca&market=&symbol=)은 그 종목 상세로 보낸다(적립식이 상세로 옮겨 갔다, 명세서 5.4)
export function dcaRedirect(to) {
  const s = dcaFromQuery(to.query)
  return s ? { path: `/stocks/${s.market}/${s.symbol}` } : true
}
