<script setup>
import { computed } from 'vue'
import { NOT_COMPUTED, NO_SECTOR_NOTE, formatPct, opIncomeText, sectorCompareNote, sectorMedianText } from '../../copy.js'
import Term from '../Term.vue'

// 명세서 5.4 업황·실적: 이 종목 값과 같은 업종 중앙값(4.3 sector_stats)을 나란히 쓴다
const props = defineProps({
  fundamentals: { type: Object, default: null },
  forecast: { type: Object, required: true },
  sectorStats: { type: Object, default: null },
})
const s = computed(() => props.sectorStats)
const op = computed(() => props.fundamentals?.op_income_yoy ?? null)
const sigma = computed(() => props.forecast.sigma_ann ?? null)
</script>

<template>
  <section class="card" aria-labelledby="biz-title">
    <h2 id="biz-title">업황·실적</h2>
    <dl>
      <div class="row">
        <dt><Term k="op_income_yoy" /></dt>
        <dd>{{ op != null ? opIncomeText(op) : NOT_COMPUTED }}</dd>
        <dd v-if="s" class="peer">{{ sectorMedianText('op', s.op_income_yoy_median, s.op_income_yoy_n, s.peers) }}</dd>
      </div>
      <div class="row">
        <dt><Term k="volatility" /> (예측)</dt>
        <dd>{{ sigma != null ? formatPct(sigma) : NOT_COMPUTED }}</dd>
        <dd v-if="s" class="peer">{{ sectorMedianText('sigma', s.sigma_ann_median, s.sigma_ann_n, s.peers) }}</dd>
      </div>
    </dl>
    <p class="note muted">{{ s ? sectorCompareNote(s.sector) : NO_SECTOR_NOTE }}</p>
    <!-- 재무와 예측의 기준일이 다를 수 있어 따로 쓴다(명세서 5.5) -->
    <p class="as-of">
      <template v-if="fundamentals?.as_of">재무 기준일 {{ fundamentals.as_of }}</template>
      <template v-if="fundamentals?.as_of && (s || forecast.as_of)"> · </template>
      <template v-if="s">업종 비교 기준일 {{ s.as_of }}</template>
      <template v-else-if="forecast.as_of">예측 기준일 {{ forecast.as_of }}</template>
    </p>
  </section>
</template>

<style scoped>
dl { margin: 0; display: flex; flex-direction: column; gap: var(--space-3); }
.row { display: flex; flex-direction: column; gap: var(--space-1); }
dt { font-size: var(--fs-sm); color: var(--text-muted); }
dd { margin: 0; font-weight: 600; font-variant-numeric: tabular-nums; }
.peer { font-weight: 400; font-size: var(--fs-sm); color: var(--text-muted); }
.note { font-size: var(--fs-xs); margin: var(--space-3) 0 0; }
</style>
