<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api.js'
import Disclaimer from '../components/Disclaimer.vue'
import BenchmarkTable from '../components/performance/BenchmarkTable.vue'
import DcaSection from '../components/performance/DcaSection.vue'
import MetricsTable from '../components/performance/MetricsTable.vue'
import SimulationSection from '../components/performance/SimulationSection.vue'
import ValueChart from '../components/performance/ValueChart.vue'
import Num from '../components/Num.vue'
import Term from '../components/Term.vue'
import { SCREEN_TEXT, BENCHMARKS, LOADING, NO_SAVED_HOLDINGS, NO_SNAPSHOT, PERF_CHART_NOTE, PERF_INTRO, PERIODS, PROFILES, SHORT_HISTORY, benchmarkOf, formatKrwKo, signedPct } from '../copy.js'
import { evaluatePayload, latest } from '../portfolio.js'
import { dcaFromQuery, periodFrom } from '../performance.js'
import { useAuthStore } from '../stores/auth.js'
import { usePortfolioStore } from '../stores/portfolio.js'

const store = usePortfolioStore()
const auth = useAuthStore()
const route = useRoute()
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
// 이틀치 이상이면 기간 수익률이 주인공 숫자, 하루치면 평가액(수익률이 0이라 뜻이 없다)
const heroReturn = computed(() => (perf.value?.summary && perf.value.series.length >= 2 ? perf.value.summary.portfolio.return : null))
// 화면 안 탭: 내 포트폴리오 | 이 방식대로 했다면(시뮬레이션) | 매월 샀다면(적립식). 한 화면에 쌓으면 차트가 여러 벌 이어져 길다
// 종목 화면 '매월 샀다면'으로 왔으면 적립식 탭을 그 종목으로 연다
const dcaStart = dcaFromQuery(route.query)
const tab = ref(dcaStart ? 'dca' : 'mine')
// 한 달 뒤 가격 범위 막대: 범위 양끝에 5% 여백을 두고 지금 평가액을 점으로 놓는다
const range = computed(() => {
  const r = perf.value?.price_range_krw
  const v = lastValue.value
  if (!r || v == null) return null
  const lo = Math.min(r[0], v) * 0.95
  const hi = Math.max(r[1], v) * 1.05
  const at = (x) => `${(((x - lo) / (hi - lo)) * 100).toFixed(1)}%`
  return { from: at(r[0]), to: at(r[1]), now: at(v), lo: r[0], hi: r[1] }
})
</script>

<template>
  <section class="page">
    <header class="page-head">
      <div>
        <h1>성과</h1>
        <p class="caption">{{ PERF_INTRO }}</p>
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

    <div v-if="auth.user" class="tabs" role="tablist" aria-label="성과 보기">
      <button id="tab-mine" type="button" role="tab" :aria-selected="tab === 'mine'" aria-controls="panel-mine" @click="tab = 'mine'">내 포트폴리오</button>
      <button id="tab-sim" type="button" role="tab" :aria-selected="tab === 'sim'" aria-controls="panel-sim" @click="tab = 'sim'">이 방식대로 했다면</button>
      <button id="tab-dca" type="button" role="tab" :aria-selected="tab === 'dca'" aria-controls="panel-dca" @click="tab = 'dca'">매월 샀다면</button>
    </div>

    <p v-if="store.error" class="form-error" role="alert">{{ store.error }}</p>

    <div v-show="tab === 'mine'" id="panel-mine" role="tabpanel" aria-labelledby="tab-mine" class="split">
      <div class="stack">
        <section class="section" aria-labelledby="perf-title" :aria-busy="perfBusy" :class="{ busy: perfBusy && perf }">
          <p v-if="perfError" class="form-error" role="alert">{{ perfError }}</p>
          <p v-else-if="empty" class="empty">{{ NO_SNAPSHOT }}</p>
          <template v-else-if="perf">
            <div class="hero-head">
              <div>
                <h2 id="perf-title" class="hero-label">{{ heroReturn !== null ? `기간 수익률 · ${perf.from}부터` : '평가액' }}</h2>
                <p v-if="heroReturn !== null" class="hero"><Num :text="signedPct(heroReturn)" /></p>
                <p v-else class="hero"><Num :text="formatKrwKo(lastValue)" /></p>
                <p class="caption">
                  <template v-if="heroReturn !== null">평가액 {{ formatKrwKo(lastValue) }} · {{ perfBench }} {{ signedPct(perf.summary.benchmark.return) }}</template>
                  <template v-else>{{ SHORT_HISTORY }}</template>
                </p>
              </div>
              <div class="seg" role="group" aria-label="기간">
                <button v-for="p in PERIODS" :key="p.label" type="button" :aria-pressed="months === p.months" :disabled="p.months && !lastAsOf" @click="months = p.months">{{ p.label }}</button>
              </div>
            </div>
            <!-- 점 하나로는 선이 그려지지 않고 기간 지표도 모두 0이라, 이틀째부터 차트와 표를 보인다 -->
            <template v-if="perf.series.length >= 2">
              <ValueChart :series="perf.series" :drawdowns="perf.drawdowns" :benchmark-label="`${perfBench} · 같은 입출금`" :price-range="perf.price_range_krw"
                :label="`평가액과 ${perfBench} 비교 차트, ${perf.from}부터 ${perf.as_of}까지`" />
              <p class="caption">{{ perf.from }} ~ {{ perf.as_of }} · {{ PERF_CHART_NOTE }}</p>
            </template>
            <MetricsTable v-if="perf.summary && perf.series.length >= 2" :summary="perf.summary" :benchmark-label="perfBench" caption="포트폴리오와 벤치마크의 수익률·변동성·낙폭" />
          </template>
          <template v-else>
            <p class="sr-only" role="status">{{ LOADING }}</p>
            <span class="skeleton" style="width: 12rem; height: 3.25rem"></span>
            <span class="skeleton" style="height: 18rem"></span>
          </template>
        </section>
      </div>

      <aside class="stack" aria-label="가격 범위와 벤치마크 비교">
        <section v-if="range" class="section" aria-labelledby="range-title">
          <h2 id="range-title"><Term k="price_range">한 달 뒤 가격 범위</Term></h2>
          <div class="range" role="img" :aria-label="`90% 확률 범위 ${formatKrwKo(range.lo)}~${formatKrwKo(range.hi)}, 지금 ${formatKrwKo(lastValue)}`">
            <span class="rail"></span>
            <span class="band" :style="{ left: range.from, width: `calc(${range.to} - ${range.from})` }"></span>
            <span class="now" :style="{ left: range.now }"></span>
          </div>
          <p class="caption range-ends"><span>{{ formatKrwKo(range.lo) }}</span><span class="ink">지금 {{ formatKrwKo(lastValue) }}</span><span>{{ formatKrwKo(range.hi) }}</span></p>
          <p class="caption">{{ SCREEN_TEXT.bandNote }}</p>
        </section>

        <section class="section" :class="{ ruled: range }" aria-labelledby="compare-title" :aria-busy="compareBusy">
          <h2 id="compare-title">지금 보유 구성과 {{ compare ? compareBench : '벤치마크' }} 비교</h2>
          <p v-if="compareError" class="form-error" role="alert">{{ compareError }}</p>
          <span v-else-if="store.loading || (compareBusy && !compare)" class="skeleton" style="height: 8rem" role="status" :aria-label="LOADING"></span>
          <BenchmarkTable v-else-if="compare" :class="{ busy: compareBusy }" :data="compare" :benchmark-label="compareBench" />
          <p v-else-if="!store.error" class="empty">{{ NO_SAVED_HOLDINGS }}</p>
        </section>
      </aside>
    </div>

    <div v-if="auth.user" v-show="tab === 'sim'" id="panel-sim" role="tabpanel" aria-labelledby="tab-sim">
      <SimulationSection :profile="profile.value" :profile-name="profile.name" :benchmark="benchmark" />
    </div>

    <div v-if="auth.user" v-show="tab === 'dca'" id="panel-dca" role="tabpanel" aria-labelledby="tab-dca">
      <DcaSection :benchmark="benchmark" :initial="dcaStart" />
    </div>

    <Disclaimer />
  </section>
</template>

<style scoped>
.controls { display: flex; gap: var(--space-2); align-items: center; flex-wrap: wrap; }
.busy { opacity: 0.6; transition: opacity 150ms; }
.section p { margin: 0; }
.hero-head { display: flex; justify-content: space-between; align-items: flex-end; gap: var(--space-2) var(--space-3); flex-wrap: wrap; margin-bottom: var(--space-2); }
.range { position: relative; height: 1.5rem; }
.rail { position: absolute; left: 0; right: 0; top: 0.5rem; height: 0.5rem; background: var(--track); }
.band { position: absolute; top: 0.5rem; height: 0.5rem; background: var(--accent-soft); }
.now { position: absolute; top: 0.25rem; width: 0.875rem; height: 0.875rem; margin-left: -0.4375rem; border-radius: 50%; background: var(--accent); border: 2px solid var(--surface); }
.range-ends { display: flex; justify-content: space-between; gap: var(--space-2); }
.ink { color: var(--text); font-weight: 600; }
</style>
