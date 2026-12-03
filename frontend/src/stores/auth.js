import { defineStore } from 'pinia'
import { api } from '../api.js'

export const useAuthStore = defineStore('auth', {
  state: () => ({ user: null, loaded: false }),
  actions: {
    async fetchMe() {
      // 로그인 전(403), backend가 꺼짐(0), API가 아직 없음(S3-2 전 404) 모두 로그아웃으로 본다
      try {
        this.user = await api('/auth/me')
      } catch {
        this.user = null
      }
      this.loaded = true
    },
  },
})
