<script setup>
import { computed, ref, watch } from 'vue'
import { ALERT_TITLES, PF_ALERTS_NONE, PF_ALERTS_NOTE, alertGoText, alertText, olderAlertsText, timeText } from '../../copy.js'
import { stripAlerts } from '../../inbox.js'
import { useNow } from '../../now.js'
import { useAlertsStore } from '../../stores/alerts.js'
import { usePortfolioStore } from '../../stores/portfolio.js'

// 포트폴리오 알림 띠(명세서 5.3): 읽지 않은 가장 새 알림 하나와 접힌 지난 알림. 목록은 알림 스토어의 것을 그대로 쓴다
const emit = defineEmits(['go'])
const alerts = useAlertsStore()
const store = usePortfolioStore()
const now = useNow()
const open = ref(false)

const strip = computed(() => stripAlerts(alerts.items, store.currentId, store.pickedAlertId))
const rows = computed(() => [...(strip.value.top ? [strip.value.top] : []), ...(open.value ? strip.value.older : [])])
watch(() => store.currentId, () => { open.value = false })

function pick(alert) {
  // 읽음 결과를 기다리지 않는다: 실패해도(서버 재시작 등) 이동은 한다
  alerts.markRead(alert.id)
  store.markPicked(store.currentId, alert.id)
  open.value = false
  emit('go', alert.type)
}
</script>

<template>
  <section v-if="strip.top || strip.older.length" class="pf-alerts" aria-labelledby="pf-alerts-title">
    <h2 id="pf-alerts-title" class="sr-only">포트폴리오 알림</h2>
    <ul v-if="rows.length" id="pf-alerts-list">
      <li v-for="a in rows" :key="a.id" class="row" :class="{ read: a.read_at }">
        <span class="dot" :class="{ on: !a.read_at }" aria-hidden="true"></span>
        <p class="what">
          <span v-if="!a.read_at" class="sr-only">읽지 않음</span>
          <strong>{{ ALERT_TITLES[a.type] }}</strong> {{ alertText(a) }}
          <time :datetime="a.created_at">{{ timeText(a.created_at, { now }) }}</time>
        </p>
        <button type="button" class="textbtn go" @click="pick(a)">{{ alertGoText(a.type) }}</button>
      </li>
    </ul>
    <p class="foot">
      <span>{{ strip.top ? PF_ALERTS_NOTE : PF_ALERTS_NONE }}</span>
      <button v-if="strip.older.length" type="button" class="textbtn" :aria-expanded="open" @click="open = !open">{{ olderAlertsText(strip.older.length, open) }}</button>
    </p>
  </section>
</template>

<style scoped>
.pf-alerts { border: 1px solid var(--border-control); border-left: 3px solid var(--accent); border-radius: var(--radius-md); overflow: hidden; background: var(--background); font-size: var(--fs-sm); }
ul { list-style: none; margin: 0; padding: 0; }
.row { display: grid; grid-template-columns: 0.5rem minmax(0, 1fr) auto; gap: var(--space-1) var(--space-2); align-items: baseline; padding: 0.625rem var(--space-3); border-bottom: 1px solid var(--border); }
.dot { width: 0.5rem; height: 0.5rem; border-radius: 50%; align-self: center; }
.dot.on { background: var(--accent); }
.what { margin: 0; text-wrap: pretty; }
.what strong { margin-right: var(--space-1); }
.what time { margin-left: var(--space-1); color: var(--text-muted); white-space: nowrap; }
.read .what { color: var(--text-muted); }
.foot { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 0 var(--space-3); margin: 0; padding: 0.375rem var(--space-3); color: var(--text-muted); }
.textbtn { border: 0; background: none; padding: 0; font: inherit; color: var(--accent); cursor: pointer; text-decoration: underline; text-underline-offset: 3px; white-space: nowrap; }
@media (max-width: 48rem) {
  .row { grid-template-columns: 0.5rem minmax(0, 1fr); }
  .go { grid-column: 2; justify-self: start; }
  .foot { flex-direction: column; align-items: flex-start; }
  .textbtn { min-height: 2.75rem; }
}
</style>
