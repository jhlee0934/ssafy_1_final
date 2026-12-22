<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api.js'
import { bellLabel } from '../copy.js'
import { useAlertsStore } from '../stores/alerts.js'
import { useAuthStore } from '../stores/auth.js'
import mark from '../assets/pago-mark.svg'
import AlertDrawer from './AlertDrawer.vue'
import AlertToasts from './AlertToasts.vue'
import Icon from './Icon.vue'

const auth = useAuthStore()
const alerts = useAlertsStore()
const route = useRoute()
const serverUp = ref(null)
const drawer = ref(null)

// 명세서 5.2 공통: 세 탭. 성과는 포트폴리오 탭에 든다
const menu = [
  { to: '/portfolio', label: '포트폴리오' },
  { to: '/stocks', label: '종목' },
  { to: '/feed', label: '뉴스' },
]
// 머리 띠·서랍은 로그인한 화면에만 둔다. 첫 이동이 끝나기 전(로그인 확인을 기다리는 동안)에는 경로가 비어 있어 guestOnly를 모른다:
// 그때 그리면 로그인 화면이 뜨기 전에 머리 띠가 잠깐 보였다 사라진다
const shell = computed(() => route.matched.length > 0 && !route.meta.guestOnly)
const isOn = (m) => route.path.startsWith(m.to)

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
    <!-- 로그인·가입 화면(guestOnly)은 머리 띠 없이 화면을 다 쓴다. 그 밖의 화면은 모두 로그인한 뒤라 '로그인' 링크가 없다 -->
    <header v-if="shell" class="header">
      <!-- 파고(波高): 파도의 높이. 변동성으로 포트폴리오 위험을 재는 서비스라 붙인 이름 -->
      <RouterLink to="/portfolio" class="brand" aria-label="파고 PAGO">
        <img :src="mark" alt="" width="28" height="28" />
        <span class="ko">파고</span><span class="en" aria-hidden="true">PAGO</span>
      </RouterLink>
      <nav class="menu" aria-label="주 메뉴">
        <RouterLink v-for="m in menu" :key="m.to" :to="m.to" :class="{ on: isOn(m) }">{{ m.label }}</RouterLink>
      </nav>
      <div class="right">
        <!-- 종은 뜻이 널리 통하는 아이콘이라 글자 대신 쓴다(명세서 5.5의 아이콘 예외). 이름과 개수는 aria-label이 전한다(배지는 눈으로 보는 용도) -->
        <button type="button" class="bell" :aria-label="bellLabel(alerts.unread)" title="알림" aria-haspopup="dialog" :aria-expanded="drawer?.opened ?? false" @click="drawer.open()">
          <Icon name="bell" />
          <span v-if="alerts.unread" class="badge">{{ alerts.unread > 99 ? '99+' : alerts.unread }}</span>
        </button>
        <RouterLink to="/me" class="account link">내 정보</RouterLink>
      </div>
    </header>
    <!-- meta.bleed: 종목 묶음 지도처럼 화면 폭을 다 쓰는 화면은 가운데 폭 제한과 여백을 뺀다. 로그인·가입(guestOnly)도 하늘이 화면을 다 덮는다.
         meta.wide: 폭 제한만 풀고 여백은 둔다(포트폴리오 탭) -->
    <main class="main" :class="{ wide: route.meta.wide, bleed: route.meta.bleed || route.meta.guestOnly }">
      <slot />
    </main>
    <footer v-if="serverUp === false" class="footer down">서버 연결 안 됨</footer>
    <template v-if="shell">
      <AlertDrawer ref="drawer" />
      <AlertToasts @open="drawer.open()" />
    </template>
  </div>
</template>

<style scoped>
.layout { min-height: 100dvh; display: flex; flex-direction: column; }
.header {
  position: sticky; top: 0; z-index: 30;
  display: flex; align-items: center; gap: 0.75rem var(--space-4);
  padding: 0.625rem var(--space-4); background: var(--header-bg); color: var(--header-text); border-bottom: 1px solid var(--header-line);
}
.brand { display: inline-flex; align-items: center; gap: var(--space-2); white-space: nowrap; }
.brand .ko { font-weight: 700; letter-spacing: -0.02em; }
.brand .en { font-size: var(--fs-sm); font-weight: 600; letter-spacing: 0.2em; color: var(--header-muted); }
.menu { display: flex; align-items: center; gap: 1.5rem; }
.menu a { display: inline-flex; align-items: center; color: var(--header-muted); white-space: nowrap; padding: 0.4rem 0; border-bottom: 2px solid transparent; transition: color 150ms; }
.menu a:hover { color: var(--header-text); }
.menu a.on { color: var(--header-text); font-weight: 600; border-bottom-color: var(--accent); }
.bell {
  position: relative; display: inline-flex; align-items: center; justify-content: center; width: 2.25rem; height: 2.25rem; padding: 0;
  border: 1px solid rgb(255 255 255 / 0.28); background: none; color: var(--header-text); cursor: pointer; transition: border-color 150ms;
}
.bell:hover, .bell[aria-expanded='true'] { border-color: var(--header-text); }
.bell:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
/* 개수는 종의 오른쪽 위에 겹친다. 자리를 따로 차지하지 않아 0개↔n개로 바뀌어도 머리 띠가 밀리지 않는다 */
.badge {
  position: absolute; top: -0.45rem; right: -0.55rem; min-width: 1.25rem; padding: 0 0.3rem; background: var(--accent); color: var(--on-accent);
  font-size: var(--fs-sm); font-weight: 600; line-height: 1.25rem; text-align: center;
}
.right { margin-left: auto; display: flex; align-items: center; gap: var(--space-3); }
.account { display: inline-flex; align-items: center; color: var(--header-text); white-space: nowrap; }
.account:hover { color: var(--header-muted); }
.main { flex: 1; width: 100%; max-width: 72rem; margin: 0 auto; padding: var(--space-4); }
.main.wide { max-width: none; }
.main.bleed { max-width: none; padding: 0; }
.footer { padding: 0.75rem var(--space-4); font-size: var(--fs-sm); color: var(--text-muted); border-top: 1px solid var(--border); }
.down { color: var(--danger); }
@media (max-width: 48rem) {
  .header { padding: 0.5rem var(--space-3); }
  /* 휴대폰에서 누르는 것은 44px 이상(명세서 5.5) */
  .menu a, .account { min-height: 2.75rem; }
  .bell { width: 2.75rem; height: 2.75rem; }
  .main { padding: var(--space-3); }
  .main.bleed { padding: 0; }
}
/* 휴대폰(360~390px): 로고 글자를 감추고 마크만 두어 세 탭·종·내 정보가 한 줄에 든다 */
@media (max-width: 30rem) {
  .brand .ko, .brand .en { display: none; }
  .header { padding: 0.375rem 0.75rem; gap: 0.5rem; }
  .menu { gap: 0.75rem; }
  .right { gap: 0.5rem; }
  /* 좁은 머리 띠는 위 여백이 6px뿐이라 배지를 종 안쪽으로 당긴다. 그대로 두면 '99+'가 화면 위로 잘리고 '내 정보'에 닿는다 */
  .badge { top: -0.25rem; right: -0.25rem; }
}
</style>
