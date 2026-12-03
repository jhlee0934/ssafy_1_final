<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api.js'
import { useAuthStore } from '../stores/auth.js'
import SearchBox from './SearchBox.vue'

const auth = useAuthStore()
const router = useRouter()
const openStock = (item) => router.push(`/stocks/${item.market}/${item.symbol}`)
const serverUp = ref(null)

const menu = [
  { to: '/portfolio', label: '포트폴리오' },
  { to: '/stocks', label: '종목' },
  { to: '/feed', label: '뉴스·공시' },
  { to: '/alerts', label: '알림' },
]

onMounted(async () => {
  // 개발 중 프록시·backend가 살아 있는지 바로 보이게 한다
  try {
    await api('/health')
    serverUp.value = true
  } catch {
    serverUp.value = false
  }
})
</script>

<template>
  <div class="layout">
    <header class="header">
      <RouterLink to="/" class="brand">포트폴리오 위험 점검</RouterLink>
      <nav class="menu" aria-label="주 메뉴">
        <RouterLink v-for="m in menu" :key="m.to" :to="m.to">{{ m.label }}</RouterLink>
      </nav>
      <SearchBox class="search" label="종목 검색" @select="openStock" />
      <RouterLink v-if="auth.user" to="/me" class="account">내 정보</RouterLink>
      <RouterLink v-else to="/login" class="account">로그인</RouterLink>
    </header>
    <main class="main">
      <slot />
    </main>
    <footer class="footer">
      <span v-if="serverUp === true">서버 연결됨</span>
      <span v-else-if="serverUp === false" class="down">서버 연결 안 됨</span>
    </footer>
  </div>
</template>

<style scoped>
.layout { min-height: 100dvh; display: flex; flex-direction: column; }
.header {
  display: flex; align-items: center; gap: 1.5rem;
  padding: 0.75rem 1.5rem; background: var(--surface); border-bottom: 1px solid var(--border);
}
.brand { font-weight: 700; }
.menu { display: flex; gap: 1rem; }
.menu a { color: var(--text-muted); padding: 0.25rem 0; }
.menu a.router-link-active { color: var(--text); box-shadow: inset 0 -2px var(--accent); }
.search { margin-left: auto; width: 16rem; }
.account { color: var(--accent); }
.main { flex: 1; width: 100%; max-width: 72rem; margin: 0 auto; padding: 1.5rem; }
.footer { padding: 0.75rem 1.5rem; font-size: 0.8rem; color: var(--text-muted); border-top: 1px solid var(--border); }
.down { color: var(--grade-5); }
</style>
