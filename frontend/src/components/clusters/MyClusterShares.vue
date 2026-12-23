<script setup>
import { computed } from 'vue'
import SmoothFold from '../SmoothFold.vue'
import { LOADING, OFF_MAP_SHARE, SCREEN_TEXT, formatPct } from '../../copy.js'

// 내 묶음별 위험 기여(명세서 5.2 /stocks): 종목 탭 사이드바 목록 위에 접어 둔다. 줄을 누르면 그 묶음을 고른다
const props = defineProps({
  // heldClusters 결과: [{ id, name, riskShare }] 위험 기여 큰 순
  chips: { type: Array, required: true },
  // heldStatus 결과: loading | error | none | list
  state: { type: String, required: true },
  selected: { type: String, default: null },
  // 위험 기여는 포트폴리오마다 따로 계산한 값이라 어느 포트폴리오 기준인지 밝힌다
  portfolioLabel: { type: String, default: '' },
  error: { type: String, default: null },
})
const emit = defineEmits(['pick'])

// 위험 기여가 큰 묶음일수록 진한 빛 색
const shade = (i) => ({ opacity: Math.max(0.25, 1 - i * 0.22) })
// 띠는 실제 비율로 그린다(묶음 몫의 합이 100%가 아니다). 남는 자리는 채권·현금·지도에 없는 종목의 몫이다(명세서 5.2)
const offMap = computed(() => Math.max(0, 1 - props.chips.reduce((s, c) => s + Math.max(c.riskShare ?? 0, 0), 0)))
</script>

<template>
  <SmoothFold class="shares">
    <template #summary>{{ SCREEN_TEXT.myRiskShare }}<span v-if="portfolioLabel" class="cap"> · {{ portfolioLabel }}</span></template>
    <p v-if="state === 'loading'" class="cap">{{ LOADING }}</p>
    <p v-else-if="state === 'error'" class="cap">{{ error }}</p>
    <p v-else-if="state === 'none'" class="cap">{{ SCREEN_TEXT.clustersNoneHeld }}</p>
    <template v-else>
      <div class="strip" aria-hidden="true">
        <span v-for="(c, i) in chips" :key="c.id" :style="{ width: `${Math.max(c.riskShare ?? 0, 0) * 100}%`, ...shade(i) }"></span>
        <span v-if="offMap > 0.0005" class="off" :style="{ width: `${offMap * 100}%` }"></span>
      </div>
      <ul class="rows">
        <li v-for="(c, i) in chips" :key="c.id">
          <button type="button" :aria-pressed="c.id === selected" @click="emit('pick', c.id)">
            <span class="sq" :style="shade(i)"></span><span class="nm">{{ c.name }}</span><span class="n">{{ c.riskShare != null ? formatPct(c.riskShare) : '-' }}</span>
          </button>
        </li>
        <li v-if="offMap > 0.0005" class="off-row">
          <span class="sq off"></span><span class="nm">{{ OFF_MAP_SHARE }}</span><span class="n">{{ formatPct(offMap) }}</span>
        </li>
      </ul>
    </template>
  </SmoothFold>
</template>

<style scoped>
.shares { border-top: 0; border-bottom: 1px solid var(--border); font-size: var(--fs-sm); }
.cap { margin: 0 0 var(--space-2); font-weight: 400; color: var(--text-muted); }
.n { font-variant-numeric: tabular-nums; }
.strip { display: flex; gap: 2px; height: 10px; margin: 0.25rem 0; border-radius: var(--radius-pill); overflow: hidden; }
.strip span, .sq { background: var(--accent); border-radius: var(--radius-xs); }
.strip .off, .sq.off { background: var(--text-muted); opacity: 0.35; }
.rows { list-style: none; margin: 0; padding: 0; }
.rows button { display: flex; align-items: center; gap: var(--space-2); width: 100%; padding: 0.375rem 0; border: 0; border-top: 1px solid var(--border);
  background: none; color: var(--text); font: inherit; text-align: left; cursor: pointer; }
.rows button[aria-pressed='true'] { font-weight: 600; color: var(--accent); }
.sq { flex: none; width: 8px; height: 8px; }
.off-row { display: flex; align-items: center; gap: var(--space-2); padding: 0.375rem 0; border-top: 1px solid var(--border); color: var(--text-muted); }
.nm { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
@media (max-width: 48rem) {
  .rows button { min-height: 2.75rem; }
}
</style>
