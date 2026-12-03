import { defineStore } from 'pinia'
import { api } from '../api.js'

// 실패는 ApiError를 그대로 던진다. 화면이 detail과 fields를 폼에 띄운다
export const useAuthStore = defineStore('auth', {
  state: () => ({ user: null, loaded: false }),
  actions: {
    async fetchMe() {
      // 로그인 전(403), backend가 꺼짐(0) 모두 로그아웃으로 본다
      try {
        this.user = await api('/auth/me')
      } catch {
        this.user = null
      }
      this.loaded = true
    },
    async signup(form) {
      this.user = await api('/auth/signup', { method: 'POST', body: form })
    },
    async login(email, password) {
      this.user = await api('/auth/login', { method: 'POST', body: { email, password } })
    },
    async logout() {
      // 요청이 실패해도(연결 끊김 등) 화면은 로그아웃 상태로 돌린다
      try {
        await api('/auth/logout', { method: 'POST' })
      } finally {
        this.user = null
      }
    },
    async update(patch) {
      this.user = await api('/auth/me', { method: 'PATCH', body: patch })
    },
    async remove(currentPassword) {
      await api('/auth/me', { method: 'DELETE', body: { current_password: currentPassword } })
      this.user = null
    },
  },
})
