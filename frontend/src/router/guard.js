// 라우터 가드의 판단만 따로 둔다. 스토어·라우터 없이 node --test로 시험하기 위해서다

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
