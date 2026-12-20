<script setup>
import { computed, ref, watch } from 'vue'
import { api } from '../../api.js'
import { DCA_AMOUNTS, DCA_LIMIT_NOTE, DCA_MODES, DCA_NO_SHARE, DCA_PICK, LOADING, benchmarkOf, dcaCaption, formatKrwKo } from '../../copy.js'
import { dcaQuery, monthOptions } from '../../performance.js'
import { latest } from '../../portfolio.js'
import { shortName } from '../../stocks.js'
import Num from '../Num.vue'
import SearchBox from '../SearchBox.vue'
import MetricsTable from './MetricsTable.vue'
import ValueChart from './ValueChart.vue'

// 적립식 시뮬레이션(명세서 3.8·5.2, JMC-90). 고른 값이 바뀔 때마다 서버가 요청 때 다시 계산한다
const props = defineProps({
  benchmark: { type: String, required: true },
  // 종목 화면에서 넘어온 종목({ market, symbol }). 이름은 응답의 name으로 채운다
  initial: { type: Object, default: null },
})

const stock = ref(props.initial && { ...props.initial, name: null })
const start = ref('2020-01')
const mode = ref('amount')
const amount = ref(300000)
const result = ref(null)
const error = ref(null)
const busy = ref(false)
const turn = latest()

// 첫 응답 전에는 오늘 기준으로 달을 늘어놓고, 응답이 오면 마지막 종가일 기준으로 맞춘다
const months = computed(() => monthOptions(result.value?.as_of ?? new Date().toISOString().slice(0, 10)))
const name = computed(() => (stock.value ? shortName(stock.value.name ?? result.value?.name ?? stock.value.symbol, stock.value.market) : ''))
const bench = computed(() => benchmarkOf(result.value?.benchmark))
const summary = computed(() => {
  const s = result.value?.summary
  // 지표표의 첫 행은 return 키를 읽는다. 적립식은 낸 돈 대비 비율(gain)을 그 자리에 둔다
  return s && { portfolio: { ...s.portfolio, return: s.portfolio.gain }, benchmark: { ...s.benchmark, return: s.benchmark.gain } }
})

// 종목·방식·금액을 연달아 바꿀 때 늦게 온 응답이 새 선택을 덮지 않게 한다
watch([stock, start, mode, amount, () => props.benchmark], async () => {
  if (!stock.value) return
  const t = turn.next()
  busy.value = true
  error.value = null
  const q = dcaQuery({ ...stock.value, start: start.value, mode: mode.value, amount: amount.value, benchmark: props.benchmark })
  try {
    const body = await api(`/simulations/dca?${q}`)
    if (turn.isLatest(t)) result.value = body
  } catch (e) {
    if (turn.isLatest(t)) {
      // 이전 종목의 결과를 남기면 고른 종목과 아래 숫자가 어긋난다
      result.value = null
      error.value = Object.values(e.fields ?? {})[0]?.[0] ?? e.detail ?? '적립식 결과를 계산하지 못했습니다.'
    }
  } finally {
    if (turn.isLatest(t)) busy.value = false
  }
}, { immediate: true })

function onSelect(item) {
  stock.value = { market: item.market, symbol: item.symbol, name: item.name }
}
</script>

<template>
  <section class="section dca" aria-labelledby="dca-title">
    <h2 id="dca-title">그때부터 매월 샀다면</h2>
    <div class="controls">
      <!-- 검색창은 SearchBox 안의 input이라 <label>로 감싸지 않고, 이름은 aria-label이 맡는다. 보이는 글은 옆 칸과 줄을 맞추려는 것이다 -->
      <div class="field">
        <span class="caption" aria-hidden="true">종목</span>
        <SearchBox label="적립식으로 계산할 종목" @select="onSelect" />
      </div>
      <label>
        <span class="caption">시작 월</span>
        <select v-model="start">
          <option v-for="m in months" :key="m" :value="m">{{ m }}</option>
        </select>
      </label>
      <div class="seg" role="group" aria-label="매수 방식">
        <button v-for="m in DCA_MODES" :key="m.value" type="button" :aria-pressed="mode === m.value" @click="mode = m.value">{{ m.label }}</button>
      </div>
      <label v-if="mode === 'amount'">
        <span class="caption">매월 금액</span>
        <select v-model.number="amount">
          <option v-for="a in DCA_AMOUNTS" :key="a" :value="a">{{ formatKrwKo(a) }}</option>
        </select>
      </label>
    </div>

    <p v-if="!stock" class="empty">{{ DCA_PICK }}</p>
    <p v-else-if="error" class="form-error" role="alert">{{ error }}</p>
    <!-- 한 주도 못 샀으면 평가액은 낸 돈 그대로이고 변동성·낙폭이 0이라, 종목 결과처럼 보이지 않게 숫자 대신 안내만 둔다 -->
    <p v-else-if="result?.summary.portfolio.shares === 0" class="empty" :class="{ busy }">{{ DCA_NO_SHARE }}</p>
    <template v-else-if="result">
      <div class="result" :aria-busy="busy" :class="{ busy }">
        <h3 class="hero-label">평가액 · {{ name }}</h3>
        <p class="hero"><Num :text="formatKrwKo(result.summary.portfolio.final_krw)" /></p>
        <p class="caption">{{ dcaCaption({ ...result.summary.portfolio, start: result.start, as_of: result.as_of, buys: result.buys }) }}</p>
        <ValueChart :series="result.series" :drawdowns="result.drawdowns" :benchmark-label="`${bench.label} · 같은 날 같은 금액`"
          :label="`${name} 적립식 평가액과 ${bench.label} 비교 차트, ${result.start}부터 ${result.as_of}까지`" />
        <MetricsTable :summary="summary" :benchmark-label="bench.label" :mine-label="name" return-label="낸 돈 대비"
          :caption="`${name} 적립식과 ${bench.label}의 낸 돈 대비 비율·변동성·낙폭`" />
      </div>
    </template>
    <template v-else>
      <p class="sr-only" role="status">{{ LOADING }}</p>
      <span class="skeleton" style="height: 18rem"></span>
    </template>
    <p class="caption">{{ DCA_LIMIT_NOTE }}</p>
  </section>
</template>

<style scoped>
.dca > p { margin: 0; }
.controls { display: flex; gap: var(--space-2); align-items: flex-end; flex-wrap: wrap; margin-bottom: var(--space-2); }
.controls :is(label, .field) { display: flex; flex-direction: column; gap: var(--space-1); }
.result { display: flex; flex-direction: column; gap: var(--space-2); }
.result p { margin: 0; }
.busy { opacity: 0.6; transition: opacity 150ms; }
</style>
