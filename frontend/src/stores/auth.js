import { defineStore } from 'pinia'
import { api } from '../api.js'
import { useBuilderStore } from './builder.js'
import { useFavoritesStore } from './favorites.js'
import { usePortfolioStore } from './portfolio.js'

// 실패는 ApiError를 그대로 던진다. 화면이 detail과 fields를 폼에 띄운다
export const useAuthStore = defineStore('auth', {
  state: () => ({ user: null, loaded: false }),
  actions: {
    // 같은 탭에서 계정이 바뀌면 앞 계정의 보유·평가가 군집 탐색 같은 화면에 남지 않게 포트폴리오 스토어를 비운다.
    // 로그아웃 상태에서 로그인할 때는 비우지 않는다: 종목 화면 '넣어 보기'가 로그인 화면을 거치며 넣어 둔 종목을 잃는다
    setUser(user) {
      if (this.user && user?.email !== this.user.email) {
        usePortfolioStore().$reset()
        useFavoritesStore().$reset()
        useBuilderStore().reset()
      }
      this.user = user
      // 새로고침 뒤 하던 처음 구성을 잇는다. 로그아웃 상태면 지운다: 같은 탭에서 다른 계정이 로그인하면 앞 계정의 구성이 보인다
      if (user) useBuilderStore().restore()
      else useBuilderStore().reset()
    },
    async fetchMe() {
      // 로그인 전(403), backend가 꺼짐(0·5xx) 모두 로그아웃 화면이지만, 하던 처음 구성은 403일 때만 지운다:
      // 배포·재시작 중에 새로고침했다고 만들던 초안이 사라지면 안 된다
      try {
        this.setUser(await api('/auth/me'))
      } catch (e) {
        if (e.status === 403) this.setUser(null)
      }
      this.loaded = true
    },
    async signup(form) {
      this.setUser(await api('/auth/signup', { method: 'POST', body: form }))
    },
    async login(email, password) {
      this.setUser(await api('/auth/login', { method: 'POST', body: { email, password } }))
    },
    async logout() {
      // 요청이 실패해도(연결 끊김 등) 화면은 로그아웃 상태로 돌린다
      try {
        await api('/auth/logout', { method: 'POST' })
      } finally {
        this.setUser(null)
      }
    },
    async update(patch) {
      this.user = await api('/auth/me', { method: 'PATCH', body: patch })
    },
    async remove(currentPassword) {
      await api('/auth/me', { method: 'DELETE', body: { current_password: currentPassword } })
      this.setUser(null)
    },
  },
})
