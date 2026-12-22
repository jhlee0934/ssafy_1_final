<script setup>
import { computed, ref, watch } from 'vue'
import { api } from '../../api.js'
import { DCA_AMOUNTS, DCA_LIMIT_NOTE, DCA_MODES, DCA_NO_SHARE, LOADING, benchmarkOf, dcaAnswerText, dcaAskText, dcaCaption, formatKrwKo } from '../../copy.js'
import { dcaQuery, monthOptions } from '../../performance.js'
import { latest } from '../../portfolio.js'
import { shortName } from '../../stocks.js'
import MetricsTable from '../performance/MetricsTable.vue'
import ValueChart from '../performance/ValueChart.vue'

// 적립식 시뮬레이션(명세서 3.8·5.4, JMC-90): 종목 상세 안에서 한 줄 결과로 보이고, 펴면 조건·차트·표가 나온다.
// 고른 값이 바뀔 때마다 서버가 요청 때 다시 계산한다
const props = defineProps({
  // { market, symbol, name }
  stock: { type: Object, required: true },
  benchmark: { type: String, default: 'kodex200' },
})

const start = ref('2020-01')
const mode = ref('amount')
const amount = ref(300000)
const result = ref(null)
const error = ref(null)
const busy = ref(false)
// 차트는 접힌 동안 칸 폭이 0이라 그릴 수 없다. 펼쳤을 때만 그린다
const open = ref(false)
const turn = latest()

// 첫 응답 전에는 오늘 기준으로 달을 늘어놓고, 응답이 오면 마지막 종가일 기준으로 맞춘다
const months = computed(() => monthOptions(result.value?.as_of ?? new Date().toISOString().slice(0, 10)))
const name = computed(() => shortName(props.stock.name ?? result.value?.name ?? props.stock.symbol, props.stock.market))
const bench = computed(() => benchmarkOf(result.value?.benchmark))
const summary = computed(() => {
  const s = result.value?.summary
  // 지표표의 첫 행은 return 키를 읽는다. 적립식은 낸 돈 대비 비율(gain)을 그 자리에 둔다
  return s && { portfolio: { ...s.portfolio, return: s.portfolio.gain }, benchmark: { ...s.benchmark, return: s.benchmark.gain } }
})
// 한 주도 못 샀으면 평가액은 낸 돈 그대로이고 변동성·낙폭이 0이라, 종목 결과처럼 보이지 않게 숫자 대신 안내만 둔다
const noShare = computed(() => result.value?.summary.portfolio.shares === 0)
const answer = computed(() => (error.value ? error.value : !result.value ? LOADING : noShare.value ? DCA_NO_SHARE : dcaAnswerText(result.value.summary.portfolio)))

const stockKey = computed(() => `${props.stock.market}:${props.stock.symbol}`)
let shownFor = null
// 종목·방식·금액을 연달아 바꿀 때 늦게 온 응답이 새 선택을 덮지 않게 한다
watch([stockKey, start, mode, amount, () => props.benchmark], async () => {
  // 종목이 바뀌면 앞 종목의 결과를 바로 지운다: 남기면 새 종목 이름 아래 앞 종목 숫자가 보인다
  if (shownFor !== stockKey.value) {
    shownFor = stockKey.value
    result.value = null
  }
  const t = turn.next()
  busy.value = true
  error.value = null
  const q = dcaQuery({ ...props.stock, start: start.value, mode: mode.value, amount: amount.value, benchmark: props.benchmark })
  try {
    const body = await api(`/simulations/dca?${q}`)
    if (turn.isLatest(t)) result.value = body
  } catch (e) {
    if (turn.isLatest(t)) {
      result.value = null
      error.value = Object.values(e.fields ?? {})[0]?.[0] ?? e.detail ?? '적립식 결과를 계산하지 못했습니다.'
    }
  } finally {
    if (turn.isLatest(t)) busy.value = false
  }
}, { immediate: true })
</script>

<template>
  <details class="dca" @toggle="open = $event.target.open">
    <summary>
      <span class="lines">
        <span class="q">{{ dcaAskText({ start, mode, amount }) }}</span>
        <span class="a" :class="{ busy }" :aria-busy="busy">{{ answer }}</span>
      </span>
    </summary>
    <div class="body">
      <div class="controls">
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
      <div v-if="result && !noShare" class="result" :class="{ busy }">
        <p class="caption">{{ dcaCaption({ ...result.summary.portfolio, start: result.start, as_of: result.as_of, buys: result.buys }) }}</p>
        <ValueChart v-if="open" :series="result.series" :drawdowns="result.drawdowns" :benchmark-label="`${bench.label} · 같은 날 같은 금액`"
          :label="`${name} 적립식 평가액과 ${bench.label} 비교 차트, ${result.start}부터 ${result.as_of}까지`" />
        <MetricsTable :summary="summary" :benchmark-label="bench.label" :mine-label="name" return-label="낸 돈 대비"
          :caption="`${name} 적립식과 ${bench.label}의 낸 돈 대비 비율·변동성·낙폭`" />
      </div>
      <p class="caption">{{ DCA_LIMIT_NOTE }}</p>
    </div>
  </details>
</template>

<style scoped>
.dca { border: 1px solid var(--border); padding: 0 0.75rem; }
.dca > summary { padding: 0.625rem 0; cursor: pointer; }
/* 삼각 표시 옆에 두 줄을 한 덩어리로 둔다 */
.lines { display: inline-flex; flex-direction: column; width: calc(100% - 1.25rem); vertical-align: top; }
.q { font-size: var(--fs-sm); color: var(--text-muted); }
.a { font-weight: 600; font-variant-numeric: tabular-nums; }
.body { display: flex; flex-direction: column; gap: var(--space-2); padding-bottom: 0.75rem; }
.controls { display: flex; gap: var(--space-2); align-items: flex-end; flex-wrap: wrap; }
.controls label { display: flex; flex-direction: column; gap: var(--space-1); }
.result { display: flex; flex-direction: column; gap: var(--space-2); }
.result p { margin: 0; }
.busy { opacity: 0.6; transition: opacity 150ms; }
@media (max-width: 48rem) {
  .dca > summary { min-height: 2.75rem; }
}
</style>
