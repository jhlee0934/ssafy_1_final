<script setup>
import { computed } from 'vue'
import { formatPct } from '../../copy.js'
import Term from '../Term.vue'

// 이 종목의 1년 예측 변동성(파랑 점)을 같은 업종 중앙값(회색 선)과 한 줄 위에 놓는다. 업종 비교가 없으면 이 종목 값만
const props = defineProps({
  name: { type: String, required: true },
  forecast: { type: Object, required: true },
  sectorStats: { type: Object, default: null },
})
const sigma = computed(() => props.forecast.sigma_ann ?? null)
const median = computed(() => props.sectorStats?.sigma_ann_median ?? null)
// 눈금 끝은 둘 중 큰 값의 1.4배. 둘 다 가운데쯤에 놓여 차이가 보이게 한다
const max = computed(() => Math.max(sigma.value ?? 0, median.value ?? 0) * 1.4 || 1)
const at = (v) => `${((v / max.value) * 100).toFixed(1)}%`
</script>

<template>
  <section v-if="sigma !== null" class="section" aria-labelledby="vol-title">
    <h3 id="vol-title"><Term k="volatility">출렁임</Term></h3>
    <div class="line" role="img"
      :aria-label="`1년 예측 변동성 ${formatPct(sigma)}${median !== null ? `, 같은 업종 가운데값 ${formatPct(median)}` : ''}`">
      <span class="rail"></span>
      <span v-if="median !== null" class="median" :style="{ left: at(median) }"></span>
      <span class="dot" :style="{ left: at(sigma) }"></span>
      <span class="end left">덜 출렁임</span><span class="end right">더 출렁임</span>
    </div>
    <ul class="caption keys">
      <li class="me"><span class="swatch dot-key" aria-hidden="true"></span>{{ name }} {{ formatPct(sigma) }}</li>
      <li v-if="median !== null"><span class="swatch med-key" aria-hidden="true"></span>같은 업종 {{ sectorStats.sigma_ann_n }}종목 가운데값 {{ formatPct(median) }}</li>
    </ul>
    <p class="caption">1년 예측 변동성 기준</p>
  </section>
</template>

<style scoped>
.line { position: relative; height: 2.25rem; }
.rail { position: absolute; left: 0; right: 0; top: 0.625rem; height: 0.375rem; background: var(--track); border-radius: var(--radius-pill); }
.median { position: absolute; top: 0.25rem; height: 1.125rem; border-left: 2px solid var(--compare); }
.dot { position: absolute; top: 0.375rem; width: 0.875rem; height: 0.875rem; margin-left: -0.4375rem; border-radius: 50%; background: var(--accent); border: 2px solid var(--surface); }
.end { position: absolute; bottom: 0; font-size: var(--fs-sm); color: var(--text-muted); }
.left { left: 0; }
.right { right: 0; }
.keys { margin: 0; padding: 0; list-style: none; }
.me { color: var(--text); font-weight: 600; }
.dot-key { border-radius: 50%; background: var(--accent); }
.med-key { width: 0; border-left: 2px solid var(--compare); }
</style>
