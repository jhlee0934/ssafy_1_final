<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../api.js'
import Disclaimer from '../components/Disclaimer.vue'
import BenchmarkTable from '../components/performance/BenchmarkTable.vue'
import MetricsTable from '../components/performance/MetricsTable.vue'
import SimulationSection from '../components/performance/SimulationSection.vue'
import ValueChart from '../components/performance/ValueChart.vue'
import { BENCHMARKS, NO_SAVED_HOLDINGS, NO_SNAPSHOT, PERF_CHART_NOTE, PERF_INTRO, PERIODS, PROFILES, benchmarkOf, formatKrw } from '../copy.js'
import { evaluatePayload, latest } from '../portfolio.js'
import { periodFrom } from '../performance.js'
import { useAuthStore } from '../stores/auth.js'
import { usePortfolioStore } from '../stores/portfolio.js'

const store = usePortfolioStore()
const auth = useAuthStore()
const profile = computed(() => PROFILES.find((p) => p.value === auth.user?.risk_profile) ?? PROFILES[1])

const benchmark = ref('kodex200')
const months = ref(null)
const perf = ref(null)
const perfError = ref(null)
const compare = ref(null)
const compareError = ref(null)
// 기간 버튼은 응답의 마지막 종가일(as_of)에서 거꾸로 센다. 첫 응답 전에는 전체만 고를 수 있다
const lastAsOf = ref(null)
const perfTurn = latest()
const compareTurn = latest()
const perfBusy = ref(false)
const compareBusy = ref(false)

// 화면에 보이는 숫자의 이름표는 그 숫자를 낸 응답의 벤치마크로 정한다. 바꾸는 동안 이름과 값이 어긋나지 않게 한다
const perfBench = computed(() => benchmarkOf(perf.value?.benchmark).label)
const compareBench = computed(() => benchmarkOf(compare.value?.benchmark).label)
// 비교표는 저장본으로 부른다. 불러오기가 실패하면 rows에 예전 편집이 남을 수 있어서다
const savedHoldings = computed(() => evaluatePayload(store.saved).holdings)
const query = (extra) => {
  const q = new URLSearchParams({ benchmark: benchmark.value, ...extra })
  if (store.currentId != null) q.set('portfolio', store.currentId)
  return q.toString()
}

async function loadPerformance() {
  const t = perfTurn.next()
  perfError.value = null
  perfBusy.value = true
  const from = periodFrom(lastAsOf.value, months.value)
  try {
    const body = await api(`/portfolio/performance?${query(from ? { from } : {})}`)
    if (!perfTurn.isLatest(t)) return
    perf.value = body
    if (!months.value) lastAsOf.value = body.as_of
  } catch (e) {
    if (perfTurn.isLatest(t)) perfError.value = e.detail ?? '성과를 계산하지 못했습니다.'
  } finally {
    if (perfTurn.isLatest(t)) perfBusy.value = false
  }
}

// 비교표는 저장된 보유로 부른다(성과 시계열도 저장 이력이라 둘이 같은 보유를 본다)
async function loadCompare() {
  const t = compareTurn.next()
  compareError.value = null
  const holdings = savedHoldings.value
  if (!holdings.length) {
    compare.value = null
    // 앞선 요청은 최신이 아니라 finally에서 끄지 않으므로 여기서 끈다
    compareBusy.value = false
    return
  }
  compareBusy.value = true
  try {
    const body = await api('/portfolio/benchmark', { method: 'POST', body: { holdings, benchmark: benchmark.value } })
    if (compareTurn.isLatest(t)) compare.value = body
  } catch (e) {
    if (compareTurn.isLatest(t)) compareError.value = e.fields?.holdings?.[0] ?? e.detail ?? '비교표를 계산하지 못했습니다.'
  } finally {
    if (compareTurn.isLatest(t)) compareBusy.value = false
  }
}

onMounted(async () => {
  await store.load()
  loadPerformance()
  loadCompare()
})
watch(benchmark, () => { loadPerformance(); loadCompare() })
watch(months, loadPerformance)

async function onPortfolio(e) {
  await store.load(Number(e.target.value))
  lastAsOf.value = null
  // 기간이 '전체'가 아니면 아래 대입이 watch(months)로 다시 부르므로 여기서 또 부르지 않는다
  if (months.value === null) loadPerformance()
  else months.value = null
  loadCompare()
}

const empty = computed(() => perf.value && !perf.value.series.length)
const lastValue = computed(() => perf.value?.series.at(-1)?.value_krw)
</script>

<template>
  <section class="page">
    <header class="page-head">
      <div>
        <h1>성과</h1>
        <p class="muted">{{ PERF_INTRO }}</p>
      </div>
      <div class="controls">
        <label v-if="store.portfolios.length > 1">
          <span class="sr-only">포트폴리오</span>
          <select :value="store.currentId" @change="onPortfolio">
            <option v-for="p in store.portfolios" :key="p.id" :value="p.id">{{ p.name }}</option>
          </select>
        </label>
        <div class="seg" role="group" aria-label="벤치마크">
          <button v-for="b in BENCHMARKS" :key="b.value" type="button" :aria-pressed="benchmark === b.value" @click="benchmark = b.value">{{ b.label }}</button>
        </div>
      </div>
    </header>

    <p v-if="store.error" class="form-error" role="alert">{{ store.error }}</p>

    <section class="card" aria-labelledby="perf-title" :aria-busy="perfBusy" :class="{ busy: perfBusy && perf }">
      <div class="card-head">
        <h2 id="perf-title">평가액</h2>
        <div class="seg" role="group" aria-label="기간">
          <button v-for="p in PERIODS" :key="p.label" type="button" :aria-pressed="months === p.months" :disabled="p.months && !lastAsOf" @click="months = p.months">{{ p.label }}</button>
        </div>
      </div>
      <p v-if="perfError" class="form-error" role="alert">{{ perfError }}</p>
      <p v-else-if="empty" class="muted">{{ NO_SNAPSHOT }}</p>
      <template v-else-if="perf">
        <p class="headline">
          {{ formatKrw(lastValue) }}
          <span v-if="perf.price_range_krw" class="muted">· 20거래일 가격 범위 {{ formatKrw(perf.price_range_krw[0]) }} ~ {{ formatKrw(perf.price_range_krw[1]) }}</span>
        </p>
        <ValueChart :series="perf.series" :drawdowns="perf.drawdowns" :benchmark-label="`${perfBench}(같은 입출금)`" :price-range="perf.price_range_krw"
          :label="`평가액과 ${perfBench} 비교 차트, ${perf.from}부터 ${perf.as_of}까지`" />
        <p class="as-of">{{ perf.from }} ~ {{ perf.as_of }} · {{ PERF_CHART_NOTE }}</p>
        <MetricsTable v-if="perf.summary" :summary="perf.summary" :benchmark-label="perfBench" caption="포트폴리오와 벤치마크의 수익률·변동성·낙폭" />
      </template>
      <p v-else class="muted" aria-busy="true">계산 중</p>
    </section>

    <section class="card" aria-labelledby="compare-title" :aria-busy="compareBusy" :class="{ busy: compareBusy && compare }">
      <div class="card-head"><h2 id="compare-title">지금 보유 구성과 {{ compare ? compareBench : '벤치마크' }} 비교</h2></div>
      <p v-if="compareError" class="form-error" role="alert">{{ compareError }}</p>
      <p v-else-if="store.loading" class="muted" aria-busy="true">불러오는 중</p>
      <BenchmarkTable v-else-if="compare" :data="compare" :benchmark-label="compareBench" />
      <p v-else-if="compareBusy" class="muted" aria-busy="true">계산 중</p>
      <p v-else-if="!store.error" class="muted">{{ NO_SAVED_HOLDINGS }}</p>
    </section>

    <SimulationSection v-if="auth.user" :profile="profile.value" :profile-name="profile.name" :benchmark="benchmark" />

    <Disclaimer />
  </section>
</template>

<style scoped>
.controls { display: flex; gap: var(--space-2); align-items: center; flex-wrap: wrap; }
.seg { display: inline-flex; border: 1px solid var(--border); border-radius: var(--radius-sm); overflow: hidden; }
.seg button { border: 0; background: var(--surface); padding: 0.35rem 0.75rem; font: inherit; font-size: var(--fs-sm); cursor: pointer; color: var(--text-muted); }
.seg button + button { border-left: 1px solid var(--border); }
.seg button[aria-pressed='true'] { background: var(--text); color: var(--surface); }
.seg button:disabled { cursor: not-allowed; opacity: 0.5; }
.busy { opacity: 0.6; transition: opacity 150ms; }
.headline { margin: 0 0 var(--space-2); font-size: var(--fs-figure); font-weight: 700; font-variant-numeric: tabular-nums; }
.headline .muted { font-size: var(--fs-sm); font-weight: 400; }
</style>
