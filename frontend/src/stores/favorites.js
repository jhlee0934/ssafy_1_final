import { defineStore } from 'pinia'
import { api } from '../api.js'
import { FAVORITE_ERROR } from '../copy.js'

// 즐겨찾기(서버 이름은 watchlist, 명세서 4.3 /watchlist). 화면은 종목의 '관심도'와 헷갈리지 않게 '즐겨찾기'라고 부른다.
// 목록의 별과 상세의 별이 같은 상태를 보도록 한 번 받아 두고, 누르면 먼저 바꿔 그린 뒤 서버 응답으로 맞춘다
const keyOf = (market, symbol) => `${market}:${symbol}`

export const useFavoritesStore = defineStore('favorites', {
  // want: 응답을 기다리는 별과 사용자가 바라는 상태(true = 담김)
  state: () => ({ keys: new Set(), want: new Map(), loaded: false, loading: null, error: null }),
  actions: {
    has(market, symbol) {
      return this.keys.has(keyOf(market, symbol))
    },
    // 서버 목록으로 맞추되 아직 응답이 오지 않은 별은 누른 상태를 다시 얹는다.
    // 서로 다른 별을 빠르게 누르면 먼저 보낸 요청의 응답(뒤에 누른 별이 없는 목록)이 늦게 올 수 있다
    applyServer(list) {
      const next = new Set((list ?? []).map((x) => keyOf(x.market, x.symbol)))
      for (const [key, on] of this.want) {
        if (on) next.add(key)
        else next.delete(key)
      }
      this.keys = next
    },
    flip(key, on) {
      const next = new Set(this.keys)
      if (on) next.add(key)
      else next.delete(key)
      this.keys = next
    },
    // 별 수십 개가 동시에 불러도 요청은 한 번이다
    load() {
      if (this.loaded) return Promise.resolve()
      this.loading ??= api('/watchlist').then(
        (list) => {
          this.applyServer(list)
          this.loaded = true
        },
        () => {
          // 못 받으면 별을 모두 빈 별로 둔다. 다음 화면에서 다시 받는다
        },
      ).finally(() => { this.loading = null })
      return this.loading
    },
    async toggle(market, symbol) {
      const key = keyOf(market, symbol)
      // 응답 전에 같은 별을 또 누르면 요청이 엇갈려 마지막 상태가 뒤집힐 수 있어 끝날 때까지 받지 않는다
      if (this.want.has(key)) return
      const on = !this.keys.has(key)
      this.want.set(key, on)
      this.flip(key, on)
      this.error = null
      try {
        const list = await api('/watchlist', { method: on ? 'POST' : 'DELETE', body: { market, symbol } })
        this.want.delete(key)
        this.applyServer(list)
      } catch (e) {
        // 이 별만 되돌린다. 그사이 누른 다른 별까지 누르기 전 상태로 돌리지 않게
        this.want.delete(key)
        this.flip(key, !on)
        this.error = e.detail ?? FAVORITE_ERROR
      }
    },
  },
})
