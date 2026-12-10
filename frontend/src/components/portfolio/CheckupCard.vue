<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { checkupHeadline, nextCheckText, sentimentText } from '../../copy.js'
import { largestGap } from '../../portfolio.js'
import { useAlertsStore } from '../../stores/alerts.js'
import { useAuthStore } from '../../stores/auth.js'
import { usePortfolioStore } from '../../stores/portfolio.js'

// 설계 4.8 주 화면 점검 카드: 늘 맨 위. 기준 안이면 한 줄로 줄인다
const props = defineProps({ result: { type: Object, required: true } })
const store = usePortfolioStore()
const auth = useAuthStore()
const alerts = useAlertsStore()
const route = useRoute()
const router = useRouter()

const alloc = computed(() => props.result.allocation)
const gap = computed(() => largestGap(alloc.value))
const next = computed(() => (auth.user?.next_check_date ? `다음 점검 ${nextCheckText(auth.user.next_check_date)}` : ''))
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
const pct = (r) => Math.round(r * 100)
const ratios = (x) => `주식 ${pct(x.stock)} · 채권 ${pct(x.bond)} · 현금 ${pct(x.cash)}`

async function openProposal() {
  await store.propose()
  await nextTick()
  document.getElementById('proposal-title')?.closest('section')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
</script>

<template>
  <section class="card checkup" :class="{ alert: switched }" aria-labelledby="checkup-title">
    <div class="card-head">
      <h2 id="checkup-title">비율 점검</h2>
      <!-- 기준 안이면 본문 한 줄에 다음 점검일을 쓰므로 머리에는 두지 않는다 -->
      <span v-if="next && gap" class="next">{{ next }}</span>
    </div>
    <p v-if="switched" class="switched" role="status">시장 심리 구간이 바뀌었습니다</p>
    <p v-if="!gap" class="ok">{{ checkupHeadline(null) }}<template v-if="next"> · {{ next }}</template></p>
    <template v-else>
      <dl class="rows">
        <div><dt>{{ sentimentText(alloc.sentiment) }} → 이번 기준</dt><dd>{{ ratios(alloc.applied) }}</dd></div>
        <div><dt>지금</dt><dd>{{ ratios(alloc.current) }}</dd></div>
      </dl>
      <div class="foot">
        <p class="headline">{{ checkupHeadline(gap) }}</p>
        <button type="button" class="button secondary small" :disabled="store.proposing || store.evaluating" @click="openProposal">
          조정안 보기
        </button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.checkup { display: flex; flex-direction: column; gap: var(--space-2); }
.checkup .card-head { margin-bottom: 0; }
.checkup.alert { border-color: var(--grade-4); box-shadow: 0 0 0 1px var(--grade-4); }
p { margin: 0; }
.next { font-size: var(--fs-sm); color: var(--text-muted); }
.switched { font-size: var(--fs-sm); font-weight: 600; color: var(--grade-4); }
.ok { font-size: var(--fs-md); }
.rows { display: flex; flex-direction: column; gap: var(--space-1); margin: 0; }
.rows div { display: flex; justify-content: space-between; gap: var(--space-3); flex-wrap: wrap; }
.rows dt { color: var(--text-muted); font-size: var(--fs-sm); }
.rows dd { margin: 0; font-variant-numeric: tabular-nums; }
.foot { display: flex; justify-content: space-between; align-items: center; gap: var(--space-3); flex-wrap: wrap; }
.headline { font-weight: 600; }
</style>
