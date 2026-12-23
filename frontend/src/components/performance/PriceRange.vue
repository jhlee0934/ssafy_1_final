<script setup>
import { SCREEN_TEXT, formatKrwKo } from '../../copy.js'
import Term from '../Term.vue'

// 한 달 뒤 가격 범위 막대(명세서 5.2). range는 usePerformance가 만든 자리와 금액이다
defineProps({ range: { type: Object, required: true } })
</script>

<template>
  <section class="section" aria-labelledby="range-title">
    <h2 id="range-title"><Term k="price_range">한 달 뒤 평가액 범위</Term></h2>
    <div class="range" role="img" :aria-label="`90% 확률 범위 ${formatKrwKo(range.lo)}~${formatKrwKo(range.hi)}, 지금 ${formatKrwKo(range.value)}`">
      <span class="rail"></span>
      <span class="band" :style="{ left: range.from, width: `calc(${range.to} - ${range.from})` }"></span>
      <span class="now" :style="{ left: range.now }"></span>
    </div>
    <p class="caption range-ends"><span>{{ formatKrwKo(range.lo) }}</span><span class="ink">지금 {{ formatKrwKo(range.value) }}</span><span>{{ formatKrwKo(range.hi) }}</span></p>
    <p class="caption">{{ SCREEN_TEXT.bandNote }}</p>
  </section>
</template>

<style scoped>
.section p { margin: 0; }
.range { position: relative; height: 1.5rem; }
.rail { position: absolute; left: 0; right: 0; top: 0.5rem; height: 0.5rem; background: var(--track); border-radius: var(--radius-pill); }
.band { position: absolute; top: 0.5rem; height: 0.5rem; background: var(--accent); opacity: 0.35; border-radius: var(--radius-pill); }
.now { position: absolute; top: 0.25rem; width: 0.875rem; height: 0.875rem; margin-left: -0.4375rem; border-radius: 50%; background: var(--accent); border: 2px solid var(--surface); }
.range-ends { display: flex; justify-content: space-between; flex-wrap: wrap; gap: var(--space-1) var(--space-2); }
.ink { color: var(--text); font-weight: 600; }
</style>
