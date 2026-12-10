import { api } from './api.js'

// 명세서 4.3 POST /events: 피드 순서(4.4 누른 횟수)에 쓰는 활동 기록. 로그인한 경우에만 보내고,
// 링크는 새 창으로 바로 열리므로 기다리지 않고 실패도 화면에 알리지 않는다
export function logOpen(loggedIn, body) {
  if (!loggedIn) return
  api('/events', { method: 'POST', body }).catch(() => {})
}
