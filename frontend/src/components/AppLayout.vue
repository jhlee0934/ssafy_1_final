<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import { loginLink as toLogin } from '../router/guard.js'
import { useAlertsStore } from '../stores/alerts.js'
import { useAuthStore } from '../stores/auth.js'
import mark from '../assets/pago-mark.svg'
import { THEME_TOGGLE } from '../copy.js'
import { theme, toggleTheme } from '../theme.js'
import AlertToasts from './AlertToasts.vue'
import Icon from './Icon.vue'
import SearchBox from './SearchBox.vue'

const auth = useAuthStore()
const alerts = useAlertsStore()
const router = useRouter()
const route = useRoute()
const loginLink = computed(() => toLogin(route.fullPath))
const openStock = (item) => router.push(`/stocks/${item.market}/${item.symbol}`)
const serverUp = ref(null)

// 명세서 5.2 공통: 맡겨 두는 사람이 매번 보는 관리 메뉴와, 직접 찾아볼 때 쓰는 둘러보기 메뉴를 나눈다
const menuGroups = [
  { label: '관리', items: [
    // '/portfolio'는 성과(/portfolio/performance)의 앞부분이라 정확히 같을 때만 고른 것으로 본다
    { to: '/portfolio', label: '포트폴리오', exact: true },
    { to: '/portfolio/performance', label: '성과' },
    { to: '/alerts', label: '알림' },
  ] },
  { label: '둘러보기', items: [
    { to: '/stocks', label: '종목' },
    { to: '/clusters', label: '종목 묶음' },
    { to: '/feed', label: '뉴스·공시' },
  ] },
]

// 알림은 로그인한 사람에게만 온다(명세서 4.5). 로그인·로그아웃·탈퇴 모두 auth.user가 바뀌는 것으로 잡는다
watch(() => auth.user?.email, (email) => (email ? alerts.start() : alerts.stop()), { immediate: true })

onMounted(async () => {
  // 개발 중 프록시·backend가 끊겼을 때만 알린다. 연결됨은 사용자에게 뜻이 없어 보이지 않는다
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
      <!-- 파고(波高): 파도의 높이. 변동성으로 포트폴리오 위험을 재는 서비스라 붙인 이름 -->
      <RouterLink to="/" class="brand" aria-label="파고 PAGO 첫 화면">
        <img :src="mark" alt="" width="28" height="28" />
        <span class="ko">파고</span><span class="en" aria-hidden="true">PAGO</span>
      </RouterLink>
      <nav class="menu" aria-label="주 메뉴">
        <div v-for="g in menuGroups" :key="g.label" class="group" role="group" :aria-label="g.label">
          <RouterLink v-for="m in g.items" :key="m.to" :to="m.to" :class="{ on: m.exact ? route.path === m.to : route.path.startsWith(m.to) }">
            {{ m.label }}
            <span v-if="m.to === '/alerts' && alerts.unread" class="badge">
              {{ alerts.unread > 99 ? '99+' : alerts.unread }}<span class="sr-only">개 읽지 않음</span>
            </span>
          </RouterLink>
        </div>
      </nav>
      <SearchBox class="search" label="종목 검색" @select="openStock" />
      <!-- 아이콘은 누르면 바뀔 모드(어두운 화면이면 해, 밝은 화면이면 달)이고 이름도 그 모드다(사용자 피드백 2026-12-21) -->
      <button type="button" class="theme" :aria-label="THEME_TOGGLE[theme]" :title="THEME_TOGGLE[theme]" @click="toggleTheme">
        <Icon :name="theme === 'dark' ? 'sun' : 'moon'" />
      </button>
      <RouterLink v-if="auth.user" to="/me" class="account link">내 정보</RouterLink>
      <!-- 로그인한 뒤 보던 화면으로 돌아오게 지금 주소를 넘긴다(사용자 피드백 2026-12-21). 가드가 막아서 온 경우와 같은 next다 -->
      <RouterLink v-else :to="loginLink" class="account link">로그인</RouterLink>
    </header>
    <!-- meta.bleed: 종목 묶음 지도처럼 화면 폭을 다 쓰는 화면은 가운데 폭 제한과 여백을 뺀다 -->
    <main class="main" :class="{ bleed: route.meta.bleed }">
      <slot />
    </main>
    <footer v-if="serverUp === false" class="footer down">서버 연결 안 됨</footer>
    <AlertToasts />
  </div>
</template>

<style scoped>
.layout { min-height: 100dvh; display: flex; flex-direction: column; }
.header {
  position: sticky; top: 0; z-index: 30;
  display: flex; align-items: center; flex-wrap: wrap; gap: 0.75rem var(--space-4);
  padding: 0.625rem var(--space-4); background: var(--header-bg); color: var(--header-text); border-bottom: 1px solid var(--header-line);
}
.brand { display: inline-flex; align-items: center; gap: var(--space-2); white-space: nowrap; }
.brand .ko { font-weight: 700; letter-spacing: -0.02em; }
.brand .en { font-size: var(--fs-sm); font-weight: 600; letter-spacing: 0.2em; color: var(--header-muted); }
/* relative: 알림 개수의 화면 읽기용 숨김 글(absolute)을 가로 스크롤 메뉴 안에 가둔다. 없으면 좁은 화면에서 페이지가 옆으로 는다 */
.menu { position: relative; display: flex; align-items: center; }
.group { display: flex; gap: 1.25rem; }
/* 두 묶음 사이 세로 구분선. 둘러보기 쪽 글자를 흐리게 하면 대비가 모자라 선과 여백으로만 나눈다.
   --header-line은 밝은 테마에서 헤더 배경과 같은 색이라, 테마 버튼 테두리와 같은 반투명 흰색을 쓴다 */
.group + .group { margin-left: 1.25rem; padding-left: 1.25rem; border-left: 1px solid rgb(255 255 255 / 0.28); }
.menu a { display: inline-flex; align-items: center; gap: 0.3rem; color: var(--header-muted); white-space: nowrap; padding: 0.4rem 0; border-bottom: 2px solid transparent; transition: color 150ms; }
.menu a:hover { color: var(--header-text); }
.menu a.on { color: var(--header-text); font-weight: 600; border-bottom-color: var(--accent); }
.badge {
  min-width: 1.25rem; padding: 0 0.3rem; background: var(--accent); color: var(--on-accent);
  font-size: var(--fs-sm); font-weight: 600; line-height: 1.25rem; text-align: center;
}
.search { margin-left: auto; width: 16rem; }
.theme { display: inline-flex; align-items: center; justify-content: center; min-width: 2rem; min-height: 2rem; padding: 0 0.375rem; border: 1px solid rgb(255 255 255 / 0.28); background: none; color: var(--header-text);
  font: inherit; font-size: var(--fs-sm); cursor: pointer; transition: border-color 150ms; }
.theme:hover { border-color: var(--header-text); }
.theme:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.account { color: var(--header-text); }
.account:hover { color: var(--header-muted); }
.main { flex: 1; width: 100%; max-width: 72rem; margin: 0 auto; padding: var(--space-4); }
.main.bleed { max-width: none; padding: 0; }
.footer { padding: 0.75rem var(--space-4); font-size: var(--fs-sm); color: var(--text-muted); border-top: 1px solid var(--border); }
.down { color: var(--danger); }
/* 좁은 화면: 메뉴와 검색창이 각자 한 줄을 차지한다 */
@media (max-width: 48rem) {
  .header { padding: 0.75rem var(--space-3); }
  .menu { order: 3; width: 100%; overflow-x: auto; }
  .search { order: 4; width: 100%; margin-left: 0; }
  .theme { margin-left: auto; min-width: 2.75rem; min-height: 2.75rem; }
  .main { padding: var(--space-3); }
  .main.bleed { padding: 0; }
}
/* 휴대폰(360~390px): 메뉴 여섯 개가 몇 px 차이로 넘쳐 옆으로 밀어야 했다(사용자 피드백 2026-12-21).
   글자와 간격을 줄여 한 줄에 넣고, 남는 폭은 두 묶음 사이에 고르게 나눈다 */
@media (max-width: 30rem) {
  .menu { justify-content: space-between; }
  .group { gap: 0.625rem; }
  .group + .group { margin-left: 0.625rem; padding-left: 0.625rem; }
  .menu a { font-size: var(--fs-sm); }
}
</style>
