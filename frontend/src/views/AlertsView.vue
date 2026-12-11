<script setup>
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ALERT_TITLES, ALERTS_EMPTY, ALERTS_LOAD_FAILED, ALERTS_TAB_EMPTY, LOADING, PORTFOLIO_GONE, alertText, timeText } from '../copy.js'
import { logOpen } from '../events.js'
import { useNow } from '../now.js'
import { ALERT_TABS, alertTarget, inTab } from '../inbox.js'
import { useAlertsStore } from '../stores/alerts.js'
import { usePortfolioStore } from '../stores/portfolio.js'

// 명세서 5.2 /alerts: 목록은 알림 스토어가 로그인 때 받고 소켓으로 더한 것을 그대로 쓴다(따로 받지 않는다)
const alerts = useAlertsStore()
const portfolio = usePortfolioStore()
const router = useRouter()
const tab = ref('all')
const gone = reactive(new Set())
const now = useNow()
// 늘 있는 live region에 문장만 바꿔 넣는다. 문장과 함께 새로 삽입한 role=status는 화면 읽기 프로그램이 놓치기 쉽다
const announce = ref('')
// 포트폴리오 목록을 기다리는 동안 다른 알림을 눌러 이동이 겹치지 않게 막는다
const busy = ref(false)
const clearing = ref(false)

const shown = computed(() => alerts.items.filter((a) => inTab(a, tab.value)))

async function open(alert) {
  if (busy.value) return
  // 읽음 결과를 기다리지 않는다: PATCH가 실패해도(서버 재시작 등) 이동은 한다
  alerts.markRead(alert.id)
  const target = alertTarget(alert)
  if (!target) return
  if (target.kind === 'portfolio') {
    // 지워진 포트폴리오면 주 화면이 첫 포트폴리오로 돌아가 다른 포트폴리오의 점검 카드를 보이게 되므로 이동하지 않는다
    busy.value = true
    try {
      await portfolio.loadList()
      if (!portfolio.portfolios.some((p) => p.id === target.id)) {
        gone.add(alert.id)
        announce.value = PORTFOLIO_GONE
        return
      }
    } catch {
      // 목록을 못 받으면 확인 없이 이동한다. 주 화면이 404를 받으면 첫 포트폴리오로 돌아간다
    } finally {
      busy.value = false
    }
    portfolio.setCurrent(target.id)
    // 누르면 읽음이 되어 점검 카드의 '읽지 않은 전환 알림' 강조가 꺼지므로, 전환 알림에서 왔다는 것을 주소로 넘긴다
    // 어느 포트폴리오의 알림인지(p)도 넘겨, 주 화면에서 다른 포트폴리오를 고르면 강조가 따라가지 않게 한다
    router.push(alert.type === 'sentiment' ? { path: '/portfolio', query: { from: 'sentiment', p: target.id } } : '/portfolio')
  } else if (target.kind === 'stock') {
    router.push(target.path)
  } else {
    window.open(target.url, '_blank', 'noopener')
    const { market, symbol } = alert.payload
    logOpen(true, { event: 'open_disclosure', market, symbol })
  }
}
async function readAll() {
  clearing.value = true
  try {
    await alerts.markAllRead()
  } finally {
    clearing.value = false
  }
}
</script>

<template>
  <section class="page">
    <header class="page-head">
      <div>
        <h1>알림 내역</h1>
        <p class="caption">읽지 않은 알림 {{ alerts.unread }}개</p>
      </div>
      <div class="tools">
        <div class="seg" role="group" aria-label="알림 종류">
          <button v-for="t in ALERT_TABS" :key="t.key" type="button" :aria-pressed="tab === t.key" @click="tab = t.key">{{ t.label }}</button>
        </div>
        <button type="button" class="button secondary small" :disabled="!alerts.unread || clearing" @click="readAll">모두 읽음</button>
      </div>
    </header>

    <p class="sr-only" role="status">{{ announce }}</p>
    <template v-if="!alerts.loaded && !alerts.items.length">
      <p v-if="alerts.failed" class="empty">{{ ALERTS_LOAD_FAILED }}</p>
      <div v-else aria-busy="true">
        <p class="sr-only">{{ LOADING }}</p>
        <span v-for="n in 5" :key="n" class="skeleton row-skel"></span>
      </div>
    </template>
    <p v-else-if="!alerts.items.length" class="empty">{{ ALERTS_EMPTY }}</p>
    <p v-else-if="!shown.length" class="empty">{{ ALERTS_TAB_EMPTY }}</p>
    <ul v-else class="list">
      <li v-for="a in shown" :key="a.id" :class="{ read: a.read_at }">
        <button type="button" class="row" @click="open(a)">
          <span class="dot" :class="{ on: !a.read_at }" aria-hidden="true" />
          <span class="head">
            <span v-if="!a.read_at" class="sr-only">읽지 않음</span>
            <strong>{{ ALERT_TITLES[a.type] ?? '알림' }}</strong>
            <span v-if="a.payload?.portfolio_name" class="chip">{{ a.payload.portfolio_name }}</span>
            <time :datetime="a.created_at">{{ timeText(a.created_at, { now }) }}</time>
          </span>
          <span class="text">{{ alertText(a) }}</span>
        </button>
        <p v-if="gone.has(a.id)" class="gone">{{ PORTFOLIO_GONE }}</p>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.tools { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
.list { list-style: none; margin: 0; padding: 0; max-width: 48rem; border-top: 1px solid var(--border); }
.list li { border-bottom: 1px solid var(--border); }
.row {
  display: grid; grid-template-columns: 0.5rem 1fr; column-gap: var(--space-2); row-gap: var(--space-1); align-items: baseline;
  width: 100%; padding: 0.75rem var(--space-2); border: 0; background: transparent; font: inherit; text-align: left; color: var(--text); cursor: pointer;
  transition: background-color 150ms;
}
.row:hover { background: var(--background); }
.row-skel { height: 3.5rem; margin-top: 2px; }
.row:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.dot { width: 0.5rem; height: 0.5rem; border-radius: 50%; align-self: center; }
.dot.on { background: var(--accent); }
.head { display: flex; align-items: center; gap: var(--space-2); font-size: var(--fs-sm); }
.head time { margin-left: auto; font-size: var(--fs-sm); color: var(--text-muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.text { grid-column: 2; font-size: var(--fs-sm); text-wrap: pretty; }
.read .head strong, .read .text { color: var(--text-muted); font-weight: 400; }
.gone { margin: 0; padding: 0 var(--space-2) 0.75rem calc(var(--space-2) * 2 + 0.5rem); font-size: var(--fs-sm); color: var(--danger); }
</style>
