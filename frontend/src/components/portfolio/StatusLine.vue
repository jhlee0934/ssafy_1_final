<script setup>
import { computed, nextTick } from 'vue'
import { checkItems, statusLineParts } from '../../copy.js'
import { useAuthStore } from '../../stores/auth.js'
import { usePortfolioStore } from '../../stores/portfolio.js'

// 주 화면 맨 위 한 줄(설계 2026-12-20): 점검 항목 수 · 다음 점검일과 조정안 버튼. 화면에 조정안 버튼은 이것 하나다
const props = defineProps({ result: { type: Object, required: true }, profileName: { type: String, required: true } })
const store = usePortfolioStore()
const auth = useAuthStore()

const count = computed(() => checkItems(props.result, props.profileName).length)
const parts = computed(() => statusLineParts(count.value, auth.user?.next_check_date, auth.user?.check_months))

function toWarnings() {
  const h = document.getElementById('warnings-title')
  h?.closest('section')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  // 키보드·화면 낭독기 사용자가 조정안 칸을 탭으로 다 지나지 않게 초점도 옮긴다
  h?.focus({ preventScroll: true })
}

async function openProposal() {
  await store.propose()
  await nextTick()
  document.getElementById('proposal-title')?.closest('section')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
</script>

<template>
  <section class="status" aria-label="지금 상태">
    <p class="line">
      <!-- 주소에 #을 붙이면 라우터 이동으로 잡혀 미저장 이탈 확인이 뜰 수 있어 버튼으로 스크롤만 한다 -->
      <button v-if="count" type="button" class="count link-button" @click="toWarnings">{{ parts[0] }}</button>
      <span v-else class="count">{{ parts[0] }}</span>
      <template v-if="parts[1]"><span class="sep" aria-hidden="true"> · </span><span class="next">{{ parts[1] }}</span></template>
    </p>
    <button type="button" class="button" :disabled="store.proposing || store.evaluating" @click="openProposal">
      {{ store.proposing ? '계산 중' : '조정안 보기' }}
    </button>
  </section>
</template>

<style scoped>
.status { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3) var(--space-4); padding: 0 0 1.25rem; }
.line { margin: 0; font-size: var(--fs-md); }
.status .count { font-weight: 600; color: var(--text); }
.link-button { border: 0; background: none; padding: 0; font: inherit; cursor: pointer; text-decoration: underline; text-underline-offset: 3px; }
.sep, .next { color: var(--text-muted); }
@media (max-width: 48rem) {
  .status { flex-direction: column; align-items: stretch; }
}
</style>
