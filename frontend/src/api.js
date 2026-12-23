// 명세서 5.1: 모든 API 호출은 이 래퍼 하나로 한다(CSRF 헤더, 오류 처리)

export class ApiError extends Error {
  constructor(status, detail, fields = null) {
    super(detail)
    this.status = status
    this.detail = detail
    // 입력 검증 오류일 때 필드별 메시지(backend config/api.py의 exception_handler)
    this.fields = fields
  }
}

const UNSAFE = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

function readCookie(name) {
  const hit = document.cookie.split('; ').find((c) => c.startsWith(`${name}=`))
  return hit ? decodeURIComponent(hit.slice(name.length + 1)) : null
}

async function csrfToken() {
  // Django는 토큰을 쓴 적이 있어야 쿠키를 준다. 첫 쓰기 요청 전에 한 번 받아 둔다
  if (!readCookie('csrftoken')) await fetch('/api/csrf', { credentials: 'same-origin' })
  return readCookie('csrftoken')
}

export async function api(path, { method = 'GET', body, signal } = {}) {
  const headers = { Accept: 'application/json' }
  if (body !== undefined && !(body instanceof FormData)) headers['Content-Type'] = 'application/json'
  let res
  try {
    if (UNSAFE.has(method)) {
      const token = await csrfToken()
      if (token) headers['X-CSRFToken'] = token
    }
    res = await fetch(`/api${path}`, {
      method,
      headers,
      credentials: 'same-origin',
      signal,
      body: body === undefined || body instanceof FormData ? body : JSON.stringify(body),
    })
  } catch (e) {
    if (e.name === 'AbortError') throw e
    throw new ApiError(0, '서버에 연결하지 못했습니다.')
  }

  if (res.status === 204) return null
  const text = await res.text()
  // 개발 프록시는 backend에 붙지 못하면 본문 없는 5xx를 준다. 연결 실패와 같은 뜻으로 0을 쓴다.
  // 본문이 있으면(Django의 HTML 오류 페이지) 서버 버그이므로 상태 코드를 그대로 둔다
  if (res.status >= 500 && text === '') throw new ApiError(0, '서버에 연결하지 못했습니다.')
  let data = null
  try {
    data = JSON.parse(text)
  } catch {
    // JSON이 아닌 응답은 detail 없이 상태 코드만 쓴다
  }
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? `요청이 실패했습니다 (${res.status}).`, data?.fields ?? null)
  return data
}
