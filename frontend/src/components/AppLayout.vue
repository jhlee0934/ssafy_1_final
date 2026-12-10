<script setup>
import { onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api.js'
import { useAlertsStore } from '../stores/alerts.js'
import { useAuthStore } from '../stores/auth.js'
import AlertToasts from './AlertToasts.vue'
import SearchBox from './SearchBox.vue'

const auth = useAuthStore()
const alerts = useAlertsStore()
const router = useRouter()
const openStock = (item) => router.push(`/stocks/${item.market}/${item.symbol}`)
const serverUp = ref(null)

const menu = [
  { to: '/portfolio', label: '포트폴리오' },
  { to: '/portfolio/performance', label: '성과' },
  { to: '/stocks', label: '종목' },
  { to: '/clusters', label: '종목 묶음' },
  { to: '/feed', label: '뉴스·공시' },
  { to: '/alerts', label: '알림' },
]

// 알림은 로그인한 사람에게만 온다(명세서 4.5). 로그인·로그아웃·탈퇴 모두 auth.user가 바뀌는 것으로 잡는다
watch(() => auth.user?.email, (email) => (email ? alerts.start() : alerts.stop()), { immediate: true })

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
        <RouterLink v-for="m in menu" :key="m.to" :to="m.to">
          {{ m.label }}
          <span v-if="m.to === '/alerts' && alerts.unread" class="badge">
            {{ alerts.unread > 99 ? '99+' : alerts.unread }}<span class="sr-only">개 읽지 않음</span>
          </span>
        </RouterLink>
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
    <AlertToasts />
  </div>
</template>

<style scoped>
.layout { min-height: 100dvh; display: flex; flex-direction: column; }
.header {
  position: sticky; top: 0; z-index: 30;
  display: flex; align-items: center; flex-wrap: wrap; gap: 0.75rem var(--space-4);
  padding: 0.75rem var(--space-4); background: var(--surface); border-bottom: 1px solid var(--border);
}
.brand { font-weight: 700; }
.menu { display: flex; gap: var(--space-3); }
.menu a { display: inline-flex; align-items: center; gap: 0.3rem; color: var(--text-muted); padding: var(--space-1) 0; }
.menu a:hover { color: var(--text); }
.menu a.router-link-active { color: var(--text); box-shadow: inset 0 -2px var(--accent); }
.badge {
  min-width: 1.15rem; padding: 0 0.3rem; border-radius: 999px; background: var(--grade-5); color: #fff;
  font-size: 0.7rem; font-weight: 700; line-height: 1.15rem; text-align: center;
}
.search { margin-left: auto; width: 16rem; }
.account { color: var(--accent); }
.main { flex: 1; width: 100%; max-width: 72rem; margin: 0 auto; padding: var(--space-4); }
.footer { padding: 0.75rem var(--space-4); font-size: 0.8rem; color: var(--text-muted); border-top: 1px solid var(--border); }
.down { color: var(--grade-5); }
/* 좁은 화면: 메뉴와 검색창이 각자 한 줄을 차지한다 */
@media (max-width: 48rem) {
  .header { padding: 0.75rem var(--space-3); }
  .menu { order: 3; width: 100%; overflow-x: auto; }
  .search { order: 4; width: 100%; margin-left: 0; }
  .main { padding: var(--space-3); }
}
</style>
