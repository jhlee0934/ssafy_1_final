<script setup>
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ALERT_TITLES, ALERTS_DRAWER_NOTE, ALERTS_EMPTY, ALERTS_LOAD_FAILED, ALERTS_TAB_EMPTY, LOADING, PORTFOLIO_GONE, alertText, timeText } from '../copy.js'
import { logOpen } from '../events.js'
import { confirmBuilderLeave, confirmLeave } from '../leave.js'
import { useNow } from '../now.js'
import { ALERT_TABS, alertTarget, inTab, switchesInPlace } from '../inbox.js'
import { useAlertsStore } from '../stores/alerts.js'
import { useBuilderStore } from '../stores/builder.js'
import { usePortfolioStore } from '../stores/portfolio.js'

// 명세서 5.2 공통 '알림 서랍': 목록은 알림 스토어가 로그인 때 받고 소켓으로 더한 것을 그대로 쓴다(따로 받지 않는다).
// <dialog>를 모달로 열어 초점 가두기·Esc 닫기·뒤 화면 비활성을 브라우저에 맡긴다(HoldingsDrawer와 같다)
const alerts = useAlertsStore()
const portfolio = usePortfolioStore()
const builder = useBuilderStore()
const router = useRouter()
const route = useRoute()
const dialog = ref(null)
// 종 단추의 aria-expanded가 읽으므로 반응형으로 둔다(dialog.open은 반응형이 아니다). Esc·바깥 누르기도 close 이벤트로 끝난다
const opened = ref(false)
const tab = ref('all')
const gone = reactive(new Set())
const now = useNow()
// 늘 있는 live region에 문장만 바꿔 넣는다. 문장과 함께 새로 삽입한 role=status는 화면 읽기 프로그램이 놓치기 쉽다
const announce = ref('')
// 포트폴리오 목록을 기다리는 동안 다른 알림을 눌러 이동이 겹치지 않게 막는다
const busy = ref(false)
const clearing = ref(false)

const shown = computed(() => alerts.items.filter((a) => inTab(a, tab.value)))

// 이미 열려 있으면 showModal이 오류를 내므로 다시 열지 않는다
function open() {
  if (!dialog.value || dialog.value.open) return
  dialog.value.showModal()
  opened.value = true
}
defineExpose({ open, opened })

// 바깥(뒤 화면 막) 누르면 닫는다. 서랍 안을 누른 것은 target이 dialog가 아니다
const onBackdrop = (e) => { if (e.target === dialog.value) dialog.value.close() }

// 모달은 뒤 화면을 막으므로 이동하면 닫는다. 같은 주소라 화면이 안 바뀌어도 닫혀야 눌린 것을 안다
function go(to) {
  router.push(to)
  dialog.value.close()
}

async function pick(alert) {
  if (busy.value) return
  // 읽음 결과를 기다리지 않는다: PATCH가 실패해도(서버 재시작 등) 이동은 한다
  alerts.markRead(alert.id)
  const target = alertTarget(alert)
  if (!target) return
  if (target.kind === 'portfolio') {
    busy.value = true
    try {
      // 지워진 포트폴리오면 주 화면이 첫 포트폴리오로 돌아가 다른 포트폴리오의 점검 카드를 보이게 되므로 이동하지 않는다
      try {
        await portfolio.loadList(route.name === 'portfolio')
        if (!portfolio.portfolios.some((p) => p.id === target.id)) {
          gone.add(alert.id)
          announce.value = PORTFOLIO_GONE
          return
        }
      } catch {
        // 목록을 못 받으면 확인 없이 이동한다. 주 화면이 404를 받으면 첫 포트폴리오로 돌아간다
      }
      if (switchesInPlace(route.name, target.id, portfolio.currentId)) {
        // 고르기 상자(PortfolioSwitcher)와 같은 길: 저장하지 않은 변경을 묻고 표를 그 포트폴리오로 다시 받는다
        // '저장'을 골랐는데 저장하지 못하면 까닭이 주 화면에 뜬다. 서랍(휴대폰은 화면 전체)이 가리지 않게 닫는다.
        // 앞서 떠 있던 오류와 가리려고 잠시 비운다(같은 문구로 또 실패해도 닫혀야 한다). 취소면 되돌린다
        const before = portfolio.error
        portfolio.error = null
        if (!((await confirmLeave(portfolio)) && (await confirmBuilderLeave(builder)))) {
          if (portfolio.error) dialog.value.close()
          else portfolio.error = before
          return
        }
        await portfolio.load(target.id)
      } else {
        // 담기 화면에서 주 화면으로 가는 길은 라우터가 묻지 않는다. 다른 포트폴리오를 열면 하던 처음 구성이 버려지므로 여기서 묻는다
        if (!builder.isFor(target.id) && !(await confirmBuilderLeave(builder))) return
        portfolio.setCurrent(target.id)
      }
    } finally {
      busy.value = false
    }
    // 누르면 읽음이 되어 포트폴리오 탭의 알림 띠에서 내려가므로, 무엇을 눌러 왔는지 스토어에 남겨 띠 맨 위에 보인다
    portfolio.markPicked(target.id, alert.id)
    go('/portfolio')
  } else if (target.kind === 'stock') {
    go(target.path)
  } else {
    // 원문은 새 창이라 서랍을 그대로 둔다(돌아와서 다음 알림을 이어 본다)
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
  <!-- 지도 위(화면 폭을 다 쓰는 meta.bleed 화면)에서만 유리 패널이고 그 밖에서는 평평한 면이다(사용자 결정 2026-12-22) -->
  <dialog ref="dialog" class="drawer" :class="{ glass: route.meta.bleed }" aria-labelledby="alerts-title" @click="onBackdrop" @close="opened = false">
    <div class="panel">
      <header class="top">
        <h2 id="alerts-title">알림 <span class="n">읽지 않음 {{ alerts.unread }}</span></h2>
        <span class="tools">
          <button type="button" class="button secondary small" :disabled="!alerts.unread || clearing" @click="readAll">모두 읽음</button>
          <button type="button" class="button secondary small" @click="dialog.close()">닫기</button>
        </span>
      </header>
      <div class="seg" role="group" aria-label="알림 종류">
        <button v-for="t in ALERT_TABS" :key="t.key" type="button" :aria-pressed="tab === t.key" @click="tab = t.key">{{ t.label }}</button>
      </div>

      <p class="sr-only" role="status">{{ announce }}</p>
      <div class="body">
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
            <button type="button" class="row" @click="pick(a)">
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
      </div>
      <p class="foot caption">{{ ALERTS_DRAWER_NOTE }}</p>
    </div>
  </dialog>
</template>

<style scoped>
/* 오른쪽에 붙은 전체 높이 서랍. 떠 있는 면이라 바탕보다 한 단계 밝은 --background에 1px 선을 둔다(명세서 5.5) */
.drawer {
  margin: 0 0 0 auto; padding: 0; width: min(26rem, 100vw); max-width: 100vw; height: 100dvh; max-height: 100dvh;
  border: 0; border-left: 1px solid var(--border); background: var(--background); color: var(--text);
}
.drawer::backdrop { background: rgb(0 0 0 / 0.55); }
.drawer.glass { background: var(--map-panel); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px); border-left-color: var(--map-line); }
/* 안의 단추(--surface)·칩(--background)이 서랍 면과 같은 색이면 묻힌다. 서랍 면이 비치게 하고 단차는 옅은 흰색으로 바꾼다.
   .drawer에 직접 두면 서랍 자신의 background까지 바뀌어 안쪽 상자에 둔다 */
.panel { display: flex; flex-direction: column; height: 100%; --surface: transparent; --background: rgb(255 255 255 / 0.06); }
.drawer.glass .panel { --border: var(--map-line); }
.top { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); padding: var(--space-3) var(--space-3) var(--space-2); }
.top h2 { margin: 0; }
.top .n { font-weight: 400; color: var(--text-muted); }
.tools { display: flex; gap: 0.375rem; }
.seg { align-self: flex-start; margin: 0 var(--space-3) var(--space-2); }
.body { flex: 1; min-height: 0; overflow-y: auto; border-top: 1px solid var(--border); }
.body .empty { padding: var(--space-3); }
.list { list-style: none; margin: 0; padding: 0; }
.list li { border-bottom: 1px solid var(--border); }
.row {
  display: grid; grid-template-columns: 0.5rem minmax(0, 1fr); column-gap: var(--space-2); row-gap: var(--space-1); align-items: baseline;
  width: 100%; padding: 0.75rem var(--space-3); border: 0; background: transparent; font: inherit; text-align: left; color: var(--text); cursor: pointer;
  transition: background-color 150ms;
}
.row:hover { background: rgb(255 255 255 / 0.05); }
.row:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.row-skel { height: 3.5rem; margin: 2px var(--space-3) 0; }
.dot { width: 0.5rem; height: 0.5rem; border-radius: 50%; align-self: center; }
.dot.on { background: var(--accent); }
.head { display: flex; align-items: center; gap: var(--space-2); min-width: 0; font-size: var(--fs-sm); }
.head time { margin-left: auto; font-size: var(--fs-sm); color: var(--text-muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.text { grid-column: 2; font-size: var(--fs-sm); text-wrap: pretty; }
.read .head strong, .read .text { color: var(--text-muted); font-weight: 400; }
.gone { margin: 0; padding: 0 var(--space-3) 0.75rem calc(var(--space-3) + var(--space-2) + 0.5rem); font-size: var(--fs-sm); color: var(--danger); }
.foot { padding: var(--space-2) var(--space-3); border-top: 1px solid var(--border); }
</style>
