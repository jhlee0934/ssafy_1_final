// 라우터 가드의 판단만 따로 둔다. 스토어·라우터 없이 node --test로 시험하기 위해서다

export function resolveRoute(to, user) {
  if (to.meta.requiresAuth && !user) return { path: '/login', query: { next: to.fullPath } }
  // 명세서 5.2: 로그인한 사용자가 첫 화면에 오면 주 화면으로 보낸다
  if (to.meta.guestOnly && user) return { path: '/portfolio' }
  return true
}

// 머리말 '로그인' 링크. 보던 화면을 next로 넘긴다. 첫 화면·가입·로그인 화면에서는 넘기지 않는다(로그인하면 주 화면으로 간다)
export function loginLink(fullPath) {
  const path = fullPath.split(/[?#]/)[0]
  return ['/', '/login', '/signup'].includes(path) ? { path: '/login' } : { path: '/login', query: { next: fullPath } }
}

// 로그인 뒤 ?next=로 돌아갈 곳. '//evil.com'·'/\evil.com'은 브라우저가 다른 사이트로 해석하므로 막는다
export function safeNext(next) {
  if (typeof next !== 'string' || !next.startsWith('/') || next.startsWith('//') || next.startsWith('/\\')) {
    return '/portfolio'
  }
  return next
}
