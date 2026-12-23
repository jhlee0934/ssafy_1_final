<script setup>
import { computed } from 'vue'
import { BENCHMARKS, LOADING, NO_SNAPSHOT, PERIODS, SHORT_HISTORY, benchmarkOf, formatKrwKo, pctOrNa, perfChartNote, signedPct } from '../../copy.js'
import { rebalanceDates } from '../../performance.js'
import Num from '../Num.vue'
import Term from '../Term.vue'
import DrawdownChart from './DrawdownChart.vue'

// 포트폴리오 탭 성과 보기의 왼쪽 칸(명세서 5.2). p는 usePerformance가 준 반응형 상태이고, 기간·벤치마크 고르기는 그 값을 바꾼다
const props = defineProps({ p: { type: Object, required: true } })

const perf = computed(() => props.p.perf)
// 화면에 보이는 숫자의 이름표는 그 숫자를 낸 응답의 벤치마크로 정한다. 바꾸는 동안 이름과 값이 어긋나지 않게 한다
const bench = computed(() => benchmarkOf(perf.value?.benchmark).short)
const marks = computed(() => rebalanceDates(perf.value?.snapshots))
// 하루치면 낙폭·수익률이 모두 0이라 뜻이 없다. 평가액을 주인공 숫자로 둔다
const mine = computed(() => (perf.value?.summary && perf.value.series.length >= 2 ? perf.value.summary.portfolio : null))
</script>

<template>
  <section class="section panel" aria-label="성과" :aria-busy="p.perfBusy" :class="{ busy: p.perfBusy && perf }">
    <p v-if="p.perfError" class="form-error" role="alert">{{ p.perfError }}</p>
    <p v-else-if="perf && !perf.series.length" class="empty">{{ NO_SNAPSHOT }}</p>
    <div v-else-if="mine" class="hero-row">
      <div>
        <h2 class="label"><Term k="max_drawdown">최대 낙폭</Term> · {{ perf.from }}부터</h2>
        <p class="hero">{{ signedPct(mine.max_drawdown) }}</p>
      </div>
      <dl class="metrics">
        <div><dt class="label">연 변동성</dt><dd class="accent">{{ pctOrNa(mine.volatility) }}</dd></div>
        <div><dt class="label">기간 수익률</dt><dd>{{ signedPct(mine.return) }}</dd></div>
      </dl>
    </div>
    <div v-else-if="perf">
      <h2 class="label">평가액(저장본)</h2>
      <p class="hero"><Num :text="formatKrwKo(p.lastValue)" /></p>
      <p class="caption">{{ SHORT_HISTORY }}</p>
    </div>
    <template v-else>
      <p class="sr-only" role="status">{{ LOADING }}</p>
      <span class="skeleton" style="width: 12rem; height: 4.5rem"></span>
    </template>
    <!-- 받기가 실패해도 다른 기간·벤치마크로 다시 해 볼 수 있게 늘 둔다 -->
    <div class="tools">
      <div v-slide class="seg" role="group" aria-label="기간">
        <button v-for="x in PERIODS" :key="x.label" type="button" :aria-pressed="p.months === x.months" :disabled="!!x.months && !p.lastAsOf" @click="p.months = x.months">{{ x.label }}</button>
      </div>
      <div v-slide class="seg quiet" role="group" aria-label="비교 지수">
        <button v-for="b in BENCHMARKS" :key="b.value" type="button" :aria-pressed="p.benchmark === b.value" @click="p.benchmark = b.value">{{ b.short }}</button>
      </div>
    </div>
    <!-- 점 하나로는 선이 그려지지 않아 이틀째부터 차트를 보인다 -->
    <template v-if="!p.perfError && mine">
      <div class="legend caption">
        <span class="items">
          <span><i class="line"></i>내 포트폴리오</span>
          <span><i class="line bench"></i>{{ bench }}</span>
          <span v-if="marks.length"><i class="dot"></i>조정 반영 ({{ marks.length }}회)</span>
        </span>
        <span>{{ perf.from }} ~ {{ perf.as_of }}</span>
      </div>
      <DrawdownChart :series="perf.series" :marks="marks" :benchmark-label="bench"
        :label="`고점 대비 낙폭 차트, ${perf.from}부터 ${perf.as_of}까지. 최대 낙폭은 내 포트폴리오 ${signedPct(mine.max_drawdown)}, ${bench} ${signedPct(perf.summary.benchmark.max_drawdown)}`" />
      <p class="caption">{{ perfChartNote(marks.length > 0) }}</p>
    </template>
    <span v-else-if="!perf && !p.perfError" class="skeleton" style="height: 21rem"></span>
  </section>
</template>

<style scoped>
.panel { gap: 0.75rem; }
.panel p { margin: 0; }
/* 새 기간을 받는 동안 숫자만 흐리게 한다. 차트까지 흐려지면 확대·축소가 깜빡임으로 끊겨 보인다 */
.hero-row, .legend { transition: opacity 150ms; }
.busy .hero-row, .busy .legend { opacity: 0.6; }
.label { margin: 0; font-size: var(--fs-sm); font-weight: 400; color: var(--text-muted); }
.hero-row { display: flex; align-items: flex-end; justify-content: space-between; flex-wrap: wrap; gap: var(--space-3) 2rem; }
.hero { font-weight: 700; line-height: 1.05; letter-spacing: -0.035em; }
.metrics { display: flex; align-items: flex-end; gap: 2rem; margin: 0; }
.metrics dd { margin: 0; font-size: var(--fs-metric); font-weight: 700; line-height: 1.1; letter-spacing: -0.025em; white-space: nowrap; }
.metrics .accent { color: var(--accent); }
.tools, .legend { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--space-2) var(--space-3); }
.tools { margin-top: var(--space-2); }
.items { display: flex; flex-wrap: wrap; gap: var(--space-1) var(--space-3); }
.items > span { display: inline-flex; align-items: center; gap: 0.4rem; white-space: nowrap; }
.line { width: 1.15rem; border-top: 2.5px solid var(--accent); }
.line.bench { border-top: 2px dashed var(--compare); }
.dot { width: 0.5rem; height: 0.5rem; border-radius: 50%; background: var(--accent); }
</style>
