import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '../stores/auth.js'
import LoginView from '../views/LoginView.vue'
import MeView from '../views/MeView.vue'
import PlaceholderView from '../views/PlaceholderView.vue'
import SignupView from '../views/SignupView.vue'
import { resolveRoute } from './guard.js'

// 명세서 5.2의 화면 목록. 화면 카드가 component를 실제 화면으로 바꾼다
const routes = [
  // 첫 화면은 없다. 로그인한 사람은 guestOnly 가드가 /login에서 주 화면으로 보낸다
  { path: '/', redirect: '/login' },
  { path: '/signup', name: 'signup', component: SignupView, meta: { title: '가입', guestOnly: true } },
  { path: '/login', name: 'login', component: LoginView, meta: { title: '로그인', guestOnly: true } },
  { path: '/me', name: 'me', component: MeView, meta: { title: '내 정보' } },
  // 차트(echarts)가 첫 묶음에 들어가지 않게 화면에 들어갈 때 받는다
  { path: '/portfolio', name: 'portfolio', component: () => import('../views/PortfolioView.vue'), meta: { title: '포트폴리오' } },
  { path: '/portfolio/performance', name: 'performance', component: () => import('../views/PerformanceView.vue'), meta: { title: '성과' } },
  { path: '/stocks', name: 'stocks', component: () => import('../views/StockListView.vue'), meta: { title: '전체 종목' } },
  { path: '/stocks/:market/:symbol', name: 'stock', component: () => import('../views/StockDashboardView.vue'), meta: { title: '종목 대시보드' } },
  { path: '/clusters', name: 'clusters', component: () => import('../views/ClusterView.vue'), meta: { title: '종목 묶음', bleed: true } },
  { path: '/feed', name: 'feed', component: () => import('../views/FeedView.vue'), meta: { title: '뉴스·공시' } },
  // 알림 내역 화면은 머리 띠의 서랍으로 옮겼다. 옛 주소만 주 화면으로 보낸다(사용자 결정 2026-12-22)
  { path: '/alerts', redirect: '/portfolio' },
  { path: '/:pathMatch(.*)*', name: 'not-found', meta: { title: '없는 페이지' } },
].map((r) => ({ component: PlaceholderView, ...r }))

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.loaded) await auth.fetchMe()
  return resolveRoute(to, auth.user)
})

// 창 제목: '화면 · 파고'. 제목이 없는 경로는 서비스 이름만.
// afterEach는 막힌 이동(저장하지 않고 나가기를 취소)에도 불리므로 그때는 제목을 그대로 둔다
router.afterEach((to, _from, failure) => {
  if (failure) return
  document.title = !to.meta.title ? '파고 PAGO' : `${to.meta.title} · 파고`
})

export default router
