import { defineStore } from 'pinia'
import { markRaw } from 'vue'
import { api } from '../api.js'
import { ALERT_TITLES, alertText } from '../copy.js'

// 명세서 5.1 alerts 스토어: 로그인한 동안 GET /alerts로 내역을 받고 ws/alerts/로 새 알림을 받는다(4.5)
export const TOAST_MS = 6000
const MAX_RETRY_MS = 30000
// 이만큼 붙어 있어야 재연결 대기를 처음(1초)으로 되돌린다. accept 직후 끊는 서버에 1초마다 다시 붙지 않게 한다
const STABLE_MS = 5000

// 로그인 회차. stop()마다 올려, 앞 회차의 늦은 응답·재연결 타이머·소켓이 다음 사용자 상태를 건드리지 않게 한다.
// state에 두면 $reset()이 0으로 되돌려 회차가 겹친다
let session = 0

export const useAlertsStore = defineStore('alerts', {
  // loaded: 처음 받기를 마쳤는지. 알림 내역이 받기 전·실패해 다시 받는 중에 '알림이 없다'고 말하지 않게 한다
  // failed: 받기가 실패해 다시 받는 중인지. 서버가 오래 내려가 있을 때 '불러오는 중'만 끝없이 띄우지 않게 한다
  state: () => ({ items: [], toasts: [], socket: null, retries: 0, running: false, loaded: false, failed: false }),
  getters: {
    unread: (s) => s.items.filter((a) => !a.read_at).length,
  },
  actions: {
    async start() {
      if (this.running) return
      this.running = true
      return this.begin(session)
    },
    async begin(mine) {
      const got = await this.load(mine)
      if (got === true) return this.connect(mine)
      // 알림 API가 아직 없으면(JMC-62 전 404) 빈 목록으로 두고 소켓도 열지 않는다.
      // 없는 주소에 30초마다 다시 붙으며 콘솔을 채우지 않으려는 것이다
      if (!got) return
      if (got.status === 404) {
        this.loaded = true
        return
      }
      // 그 밖의 실패(로그인 순간 서버 재시작 중 502·연결 실패)는 소켓 재연결처럼 늦춰 다시 받는다
      this.failed = true
      setTimeout(() => { if (mine === session) this.begin(mine) }, this.backoff())
    },
    // 받기에 성공했으면 true, 실패했으면 그 오류, 로그인 회차가 바뀌었으면 false
    async load(mine) {
      let items = null
      let failed = null
      try {
        items = await api('/alerts')
      } catch (e) {
        failed = e
      }
      if (mine !== session) return false
      // 다시 받기가 실패하면(서버 재시작 직후 502 등) 가진 목록을 지우지 않는다
      if (items === null) return failed
      // 바꿔 끼우지 않고 합친다: 요청을 보낸 뒤 소켓으로 먼저 온 알림이 응답에 없을 수 있다. 같은 id는 서버 행(read_at 최신)을 쓴다
      const merged = new Map(this.items.map((a) => [a.id, a]))
      for (const a of items) merged.set(a.id, a)
      this.items = [...merged.values()].sort((x, y) => (x.created_at < y.created_at ? 1 : -1))
      this.loaded = true
      this.failed = false
      return true
    },
    connect(mine) {
      const scheme = location.protocol === 'https:' ? 'wss' : 'ws'
      // markRaw: Pinia가 소켓을 반응형 프록시로 감싸지 않게 한다(감싸면 닫기·비교가 원본과 어긋난다)
      const ws = markRaw(new WebSocket(`${scheme}://${location.host}/ws/alerts/`))
      let stable = null
      ws.onopen = () => {
        // 붙을 때마다 내역을 다시 받는다. 처음엔 GET 응답과 소켓 연결 사이에, 다시 붙을 땐 끊긴 동안 생긴 알림을 놓치지 않게 한다
        if (mine === session) this.load(mine)
        stable = setTimeout(() => { if (this.socket === ws) this.retries = 0 }, STABLE_MS)
      }
      ws.onmessage = (e) => {
        if (mine !== session) return
        try {
          this.receive(JSON.parse(e.data))
        } catch {
          // 모양이 깨진 메시지 하나로 소켓 처리 전체가 멈추지 않게 버린다
        }
      }
      ws.onclose = () => {
        clearTimeout(stable)
        if (mine !== session || this.socket !== ws) return
        // 서버 재시작·네트워크 끊김 뒤 다시 붙는다
        setTimeout(() => { if (mine === session && this.socket === ws) this.connect(mine) }, this.backoff())
      }
      this.socket = ws
    },
    backoff() {
      return Math.min(MAX_RETRY_MS, 1000 * 2 ** this.retries++)
    },
    receive(alert) {
      // 다시 붙은 직후 같은 알림이 GET과 소켓으로 두 번 올 수 있다. id로 한 번만 넣는다
      if (this.items.some((a) => a.id === alert.id)) return
      this.items.unshift(alert)
      this.toasts.push({ id: alert.id, title: ALERT_TITLES[alert.type] ?? '알림', text: alertText(alert) })
      setTimeout(() => this.dismiss(alert.id), TOAST_MS)
    },
    // 실패해도(서버 재시작 502 등) 목록을 그대로 두고 던지지 않는다. 알림 내역은 읽음 결과를 기다리지 않고 이동한다
    async markRead(id) {
      if (this.items.find((a) => a.id === id)?.read_at) return
      const mine = session
      let row
      try {
        row = await api(`/alerts/${id}`, { method: 'PATCH' })
      } catch {
        return
      }
      if (mine !== session) return
      this.items = this.items.map((a) => (a.id === id ? row : a))
    },
    // 일괄 읽음 API가 없어 건마다 보낸다(목록은 최대 50건, 명세서 4.3)
    async markAllRead() {
      await Promise.all(this.items.filter((a) => !a.read_at).map((a) => this.markRead(a.id)))
    },
    dismiss(id) {
      this.toasts = this.toasts.filter((t) => t.id !== id)
    },
    stop() {
      session++
      const ws = this.socket
      this.$reset()
      ws?.close()
    },
  },
})
