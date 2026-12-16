import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '../stores/auth.js'
import HomeView from '../views/HomeView.vue'
import LoginView from '../views/LoginView.vue'
import MeView from '../views/MeView.vue'
import PlaceholderView from '../views/PlaceholderView.vue'
import SignupView from '../views/SignupView.vue'
import { resolveRoute } from './guard.js'

// 명세서 5.2의 화면 목록. 화면 카드가 component를 실제 화면으로 바꾼다
const routes = [
  { path: '/', name: 'home', component: HomeView, meta: { title: '첫 화면', guestOnly: true } },
  { path: '/signup', name: 'signup', component: SignupView, meta: { title: '가입', guestOnly: true } },
  { path: '/login', name: 'login', component: LoginView, meta: { title: '로그인', guestOnly: true } },
  { path: '/me', name: 'me', component: MeView, meta: { title: '내 정보', requiresAuth: true } },
  // 차트(echarts)가 첫 묶음에 들어가지 않게 화면에 들어갈 때 받는다
  { path: '/portfolio', name: 'portfolio', component: () => import('../views/PortfolioView.vue'), meta: { title: '포트폴리오', requiresAuth: true } },
  { path: '/portfolio/performance', name: 'performance', component: () => import('../views/PerformanceView.vue'), meta: { title: '성과', requiresAuth: true } },
  { path: '/stocks', name: 'stocks', component: () => import('../views/StockListView.vue'), meta: { title: '전체 종목' } },
  { path: '/stocks/:market/:symbol', name: 'stock', component: () => import('../views/StockDashboardView.vue'), meta: { title: '종목 대시보드' } },
  { path: '/clusters', name: 'clusters', component: () => import('../views/ClusterView.vue'), meta: { title: '종목 묶음', bleed: true } },
  { path: '/feed', name: 'feed', component: () => import('../views/FeedView.vue'), meta: { title: '뉴스·공시', requiresAuth: true } },
  { path: '/alerts', name: 'alerts', component: () => import('../views/AlertsView.vue'), meta: { title: '알림 내역', requiresAuth: true } },
  { path: '/:pathMatch(.*)*', name: 'not-found', meta: { title: '없는 페이지' } },
].map((r) => ({ component: PlaceholderView, ...r }))

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.loaded) await auth.fetchMe()
  return resolveRoute(to, auth.user)
})

// 창 제목: 첫 화면은 서비스 이름만, 나머지는 '화면 · 파고'.
// afterEach는 막힌 이동(저장하지 않고 나가기를 취소)에도 불리므로 그때는 제목을 그대로 둔다
router.afterEach((to, _from, failure) => {
  if (failure) return
  document.title = to.name === 'home' || !to.meta.title ? '파고 PAGO' : `${to.meta.title} · 파고`
})

export default router
