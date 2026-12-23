<script setup>
import { computed } from 'vue'
import { BENCHMARKS, LOADING, NO_SAVED_HOLDINGS, NO_SNAPSHOT, PERF_CHART_NOTE, PERF_INTRO, PERIODS, SHORT_HISTORY, benchmarkOf, formatKrwKo, signedPct } from '../../copy.js'
import Num from '../Num.vue'
import BenchmarkTable from './BenchmarkTable.vue'
import MetricsTable from './MetricsTable.vue'
import ValueChart from './ValueChart.vue'

// 포트폴리오 탭 성과 보기의 왼쪽 칸(명세서 5.2). p는 usePerformance가 준 반응형 상태이고, 기간·벤치마크 고르기는 그 값을 바꾼다
const props = defineProps({ p: { type: Object, required: true } })

const perf = computed(() => props.p.perf)
// 화면에 보이는 숫자의 이름표는 그 숫자를 낸 응답의 벤치마크로 정한다. 바꾸는 동안 이름과 값이 어긋나지 않게 한다
const perfBench = computed(() => benchmarkOf(perf.value?.benchmark).label)
const compareBench = computed(() => benchmarkOf(props.p.compare?.benchmark).label)
// 이틀치 이상이면 기간 수익률이 주인공 숫자, 하루치면 평가액(수익률이 0이라 뜻이 없다)
const heroReturn = computed(() => (perf.value?.summary && perf.value.series.length >= 2 ? perf.value.summary.portfolio.return : null))
</script>

<template>
  <div class="stack">
    <section class="section" aria-label="성과" :aria-busy="p.perfBusy" :class="{ busy: p.perfBusy && perf }">
      <p v-if="p.perfError" class="form-error" role="alert">{{ p.perfError }}</p>
      <p v-else-if="perf && !perf.series.length" class="empty">{{ NO_SNAPSHOT }}</p>
      <template v-else-if="perf">
        <h2 class="hero-label">{{ heroReturn !== null ? `기간 수익률 · ${perf.from}부터` : '평가액(저장본)' }}</h2>
        <p class="hero"><Num :text="heroReturn !== null ? signedPct(heroReturn) : formatKrwKo(p.lastValue)" /></p>
        <p class="caption">
          <template v-if="heroReturn !== null">평가액 {{ formatKrwKo(p.lastValue) }}(저장본) · {{ perfBench }} {{ signedPct(perf.summary.benchmark.return) }}</template>
          <template v-else>{{ SHORT_HISTORY }}</template>
        </p>
      </template>
      <template v-else>
        <p class="sr-only" role="status">{{ LOADING }}</p>
        <span class="skeleton" style="width: 12rem; height: 3.25rem"></span>
        <span class="skeleton" style="height: 18rem"></span>
      </template>
      <!-- 받기가 실패해도 다른 기간·벤치마크로 다시 해 볼 수 있게 늘 둔다 -->
      <div class="tools">
        <div v-slide class="seg" role="group" aria-label="기간">
          <button v-for="x in PERIODS" :key="x.label" type="button" :aria-pressed="p.months === x.months" :disabled="!!x.months && !p.lastAsOf" @click="p.months = x.months">{{ x.label }}</button>
        </div>
        <div v-slide class="seg" role="group" aria-label="벤치마크">
          <button v-for="b in BENCHMARKS" :key="b.value" type="button" :aria-pressed="p.benchmark === b.value" @click="p.benchmark = b.value">{{ b.label }}</button>
        </div>
      </div>
      <!-- 점 하나로는 선이 그려지지 않고 기간 지표도 모두 0이라, 이틀째부터 차트와 표를 보인다 -->
      <template v-if="!p.perfError && perf?.series.length >= 2">
        <ValueChart :series="perf.series" :drawdowns="perf.drawdowns" :benchmark-label="`${perfBench} · 같은 입출금`" :price-range="perf.price_range_krw"
          :label="`평가액과 ${perfBench} 비교 차트, ${perf.from}부터 ${perf.as_of}까지`" />
        <p class="caption">{{ perf.from }} ~ {{ perf.as_of }} · {{ PERF_CHART_NOTE }}</p>
        <MetricsTable v-if="perf.summary" :summary="perf.summary" :benchmark-label="perfBench" caption="포트폴리오와 벤치마크의 수익률·변동성·낙폭" />
      </template>
      <p class="caption">{{ PERF_INTRO }}</p>
    </section>

    <section class="section" aria-labelledby="compare-title" :aria-busy="p.compareBusy">
      <h2 id="compare-title">저장한 보유 구성과 {{ p.compare ? compareBench : '벤치마크' }} 비교</h2>
      <p v-if="p.compareError" class="form-error" role="alert">{{ p.compareError }}</p>
      <span v-else-if="p.compareBusy && !p.compare" class="skeleton" style="height: 8rem" role="status" :aria-label="LOADING"></span>
      <div v-else-if="p.compare" :class="{ busy: p.compareBusy }">
        <BenchmarkTable :data="p.compare" :benchmark-label="compareBench" />
      </div>
      <p v-else class="empty">{{ NO_SAVED_HOLDINGS }}</p>
    </section>
  </div>
</template>

<style scoped>
.busy { opacity: 0.6; transition: opacity 150ms; }
.section p { margin: 0; }
.tools { display: flex; justify-content: space-between; flex-wrap: wrap; gap: var(--space-2) var(--space-3); margin: var(--space-3) 0 var(--space-2); }
</style>
