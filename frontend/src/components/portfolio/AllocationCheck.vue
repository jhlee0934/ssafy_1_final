<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { SCREEN_TEXT, GROUP_NAME, allocBasisText, nextCheckLine } from '../../copy.js'
import { ALLOCATION_BAND } from '../../portfolio.js'
import { useAlertsStore } from '../../stores/alerts.js'
import { useAuthStore } from '../../stores/auth.js'
import { usePortfolioStore } from '../../stores/portfolio.js'

// 비율 점검(설계 4.8, 2차 개편): 이번 기준 막대 아래 지금 막대를 두고, 지금 막대에 기준 경계선을 겹쳐 한 그림으로 본다.
// 다음 점검일과 시장 심리는 보조 글자로 내리고, 조정안 버튼은 화면에 이것 하나다
const props = defineProps({ result: { type: Object, required: true } })
const store = usePortfolioStore()
const auth = useAuthStore()
const alerts = useAlertsStore()
const route = useRoute()
const router = useRouter()

const GROUPS = ['stock', 'bond', 'cash']
const alloc = computed(() => props.result.allocation)
const parts = (x) => GROUPS.map((g) => ({ g, v: Math.max(0, x[g]) }))
// 기준 경계: 주식|채권, 채권|현금 두 곳
const ticks = computed(() => [alloc.value.applied.stock, alloc.value.applied.stock + alloc.value.applied.bond])
const gaps = computed(() => GROUPS.map((g) => {
  const d = alloc.value.current[g] - alloc.value.applied[g]
  return { g, d, over: Math.abs(d) > ALLOCATION_BAND + 1e-9 }
}))
const pctp = (d) => `${d > 0 ? '+' : d < 0 ? '−' : ''}${(Math.abs(d) * 100).toFixed(1)}`
const ratio = (x) => GROUPS.map((g) => `${GROUP_NAME[g]} ${Math.round(x[g] * 100)}%`).join(', ')
const next = computed(() => (auth.user?.next_check_date ? nextCheckLine(auth.user.next_check_date, auth.user.check_months) : ''))

// 전환 알림이 난 동안 강조한다(설계 4.8). 알림 내역에서 그 알림을 눌러 오면 이미 읽음이라 주소(?from=sentiment&p=id)로도 켠다.
// 주소의 값은 처음 한 번만 담고 주소에서 지운다: 남겨 두면 새로고침해도 강조가 다시 켜진다.
// 담은 값도 다른 포트폴리오를 고르면 버린다(p가 가리킨 포트폴리오에만 해당한다)
const fromAlert = ref(route.query.from === 'sentiment' ? Number(route.query.p) : null)
if (route.query.from !== undefined || route.query.p !== undefined) {
  const { from: _from, p: _p, ...rest } = route.query
  router.replace({ query: rest })
}
watch(() => store.currentId, (id) => { if (id !== fromAlert.value) fromAlert.value = null })
const switched = computed(() => (fromAlert.value !== null && fromAlert.value === store.currentId) || alerts.items.some((a) => a.type === 'sentiment' && !a.read_at))

async function openProposal() {
  await store.propose()
  await nextTick()
  document.getElementById('proposal-title')?.closest('section')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
</script>

<template>
  <section class="check" :class="{ alert: switched }" aria-labelledby="checkup-title">
    <div class="main">
      <div class="section-head">
        <h2 id="checkup-title">자산 배분</h2>
        <span class="caption">기준 대비 현재</span>
      </div>
      <p v-if="switched" class="switched" role="status">{{ SCREEN_TEXT.sentimentSwitched }}</p>
      <div class="bars">
        <span class="label">기준</span>
        <div class="alloc-bar" role="img" :aria-label="`이번 기준 ${ratio(alloc.applied)}`">
          <span v-for="p in parts(alloc.applied)" :key="p.g" class="part" :class="p.g" :style="{ flexGrow: p.v }">{{ p.v >= 0.09 ? `${GROUP_NAME[p.g]} ${Math.round(p.v * 100)}%` : '' }}</span>
        </div>
        <span class="label now">현재</span>
        <div class="alloc-bar" role="img" :aria-label="`지금 ${ratio(alloc.current)}`">
          <span v-for="p in parts(alloc.current)" :key="p.g" class="part" :class="p.g" :style="{ flexGrow: p.v }">{{ p.v >= 0.09 ? `${GROUP_NAME[p.g]} ${Math.round(p.v * 100)}%` : '' }}</span>
          <span v-for="(t, i) in ticks" :key="i" class="tick" :style="{ left: `${(t * 100).toFixed(2)}%` }" aria-hidden="true"></span>
        </div>
      </div>
      <p class="caption basis">{{ allocBasisText(alloc) }}</p>
    </div>

    <div class="side">
      <div>
        <p class="label">기준과의 차이 · 허용 ±{{ Math.round(ALLOCATION_BAND * 100) }}%p</p>
        <ul class="gaps">
          <li v-for="x in gaps" :key="x.g">
            <span>{{ GROUP_NAME[x.g] }}</span>
            <span class="num" :class="{ over: x.over }">{{ pctp(x.d) }}<span class="unit">%p</span><template v-if="x.over"> 벗어남</template></span>
          </li>
        </ul>
      </div>
      <button type="button" class="button" :disabled="store.proposing || store.evaluating" @click="openProposal">
        {{ store.proposing ? '계산 중' : '조정안 보기' }}
      </button>
      <p v-if="next" class="caption">{{ next }}</p>
    </div>
  </section>
</template>

<style scoped>
.check { display: grid; grid-template-columns: minmax(0, 1fr) 15rem; gap: var(--space-4) 3.5rem; padding: 1.75rem 0; border-bottom: 1px solid var(--border); scroll-margin-top: 5rem; }
/* 심리 구간이 바뀌면 왼쪽 파랑 선과 글자로 알린다(등급 색은 상태 색으로 쓰지 않는다) */
.check.alert { padding-left: var(--space-3); border-left: 3px solid var(--accent); }
.main, .side { display: flex; flex-direction: column; gap: 0.625rem; min-width: 0; }
.switched { margin: 0; font-size: var(--fs-sm); font-weight: 600; color: var(--accent); }
.label { margin: 0; font-size: var(--fs-sm); font-weight: 600; letter-spacing: 0.04em; color: var(--text-muted); }
.label.now { color: var(--text); }
.bars { display: grid; grid-template-columns: 2.75rem minmax(0, 1fr); gap: 0.875rem 0.75rem; align-items: center; }
.alloc-bar { position: relative; display: flex; height: 1.875rem; }
.part {
  flex: 0 1 0; min-width: 0; display: flex; align-items: center; padding: 0 var(--space-2); border-right: 2px solid var(--surface);
  font-size: var(--fs-sm); font-weight: 600; white-space: nowrap; overflow: hidden; color: var(--on-fill-light);
}
.part.stock { background: var(--asset-stock); }
.part.bond { background: var(--asset-bond); }
.part.cash { background: var(--asset-cash); color: var(--on-fill-dark); }
.tick { position: absolute; top: -0.375rem; bottom: -0.375rem; width: 2px; margin-left: -1px; background: var(--ink); }
.basis { padding-left: 3.5rem; }
.gaps { margin: var(--space-1) 0 0; padding: 0; list-style: none; }
.gaps li { display: flex; justify-content: space-between; gap: var(--space-3); padding: 0.375rem 0; border-bottom: 1px solid var(--border); }
.gaps .num { font-weight: 600; }
.over { color: var(--danger); }
.side .button { width: 100%; }
@media (max-width: 48rem) {
  .check { grid-template-columns: minmax(0, 1fr); }
  .basis { padding-left: 0; }
}
</style>
