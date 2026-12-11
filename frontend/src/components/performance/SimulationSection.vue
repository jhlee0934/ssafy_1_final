<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../../api.js'
import { CHECK_STATUS, NO_SIMULATION, SIM_CHART_NOTE, SIM_LIMIT_NOTE, SIM_TRADES_NOTE, benchmarkOf, formatKrw, pctOrNa, periodText, ratioText, sentimentZoneText, simIntro, tradeText } from '../../copy.js'
import { latest } from '../../portfolio.js'
import { appliedDates, profileSims } from '../../performance.js'
import AllocationChart from './AllocationChart.vue'
import MetricsTable from './MetricsTable.vue'
import ValueChart from './ValueChart.vue'

const props = defineProps({
  profile: { type: String, required: true },
  profileName: { type: String, required: true },
  benchmark: { type: String, required: true },
})

const sims = ref([])
const listed = ref(false)
const listError = ref(null)
const selected = ref(null)
const detail = ref(null)
const detailError = ref(null)
const loading = ref(false)
const turn = latest()

const mine = computed(() => profileSims(sims.value, props.profile))
const checks = computed(() => (detail.value?.checks ?? []).slice().reverse())
const retMax = computed(() => Math.max(1e-9, ...mine.value.map((s) => s.summary.return ?? 0)))

onMounted(async () => {
  try {
    sims.value = (await api(`/simulations?risk_profile=${props.profile}`)).results
    listed.value = true
    selected.value = mine.value.find((s) => s.seed_krw === 10000000 && s.check_months === 6)?.id ?? mine.value[0]?.id ?? null
  } catch (e) {
    listError.value = e.detail ?? '시뮬레이션 목록을 받지 못했습니다.'
  }
})

// 시뮬레이션이나 벤치마크를 빠르게 바꿀 때 늦게 온 응답이 새 선택을 덮지 않게 한다
watch([selected, () => props.benchmark], async ([id, bench]) => {
  if (!id) return
  const t = turn.next()
  loading.value = true
  detailError.value = null
  try {
    const body = await api(`/simulations/${id}?benchmark=${bench}`)
    if (turn.isLatest(t)) detail.value = body
  } catch (e) {
    if (turn.isLatest(t)) {
      // 이전 행의 상세를 남기면 표에서 고른 행과 아래 상세가 어긋난다(MR !79 리뷰)
      detail.value = null
      detailError.value = e.detail ?? '시뮬레이션을 받지 못했습니다.'
    }
  } finally {
    if (turn.isLatest(t)) loading.value = false
  }
})

// 이름표는 응답의 벤치마크로 정한다. 바꾸는 동안 이름과 숫자가 어긋나지 않게 한다
const bench = computed(() => benchmarkOf(detail.value?.benchmark))
const statusOf = (c) => (c.error ? CHECK_STATUS.error : c.applied ? CHECK_STATUS.applied : CHECK_STATUS.none)
const seedText = (n) => `${Math.round(n / 10000).toLocaleString('ko-KR')}만 원`
</script>

<template>
  <section class="section sim" aria-labelledby="sim-title">
    <h2 id="sim-title">2020년부터 이 서비스로 관리했다면</h2>
    <p class="caption">{{ simIntro(profileName) }}</p>
    <p class="caption">{{ SIM_LIMIT_NOTE }}</p>
    <p v-if="listError" class="form-error" role="alert">{{ listError }}</p>
    <p v-else-if="listed && !mine.length" class="empty">{{ NO_SIMULATION }}</p>

    <div v-if="mine.length" class="table-scroll">
      <table class="data-table list">
        <caption class="sr-only">{{ profileName }} 시뮬레이션 {{ mine.length }}개 비교</caption>
        <thead>
          <tr>
            <th scope="col">시작 금액</th><th scope="col">점검 주기</th><th scope="col" class="num">마지막 평가액</th>
            <th scope="col" class="num">수익률</th><th scope="col" class="bar-col"><span class="sr-only">수익률 막대</span></th>
            <th scope="col" class="num">실현 변동성</th><th scope="col" class="num">최대 낙폭</th><th scope="col" class="num">반영 / 점검</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in mine" :key="s.id" :class="{ on: s.id === selected }" @click="selected = s.id">
            <td>
              <button type="button" class="pick" :aria-pressed="s.id === selected" @click.stop="selected = s.id">{{ seedText(s.seed_krw) }}</button>
            </td>
            <td>{{ periodText(s.check_months) }}</td>
            <td class="num">{{ formatKrw(s.summary.final_krw) }}</td>
            <td class="num">{{ pctOrNa(s.summary.return) }}</td>
            <!-- 아홉 행의 수익률을 같은 눈금 막대로 놓아 시작 금액·주기에 따른 차이가 보이게 한다 -->
            <td class="bar-col" aria-hidden="true"><span class="ret-track"><span v-if="s.summary.return > 0" class="ret-bar" :class="{ on: s.id === selected }" :style="{ width: `${(s.summary.return / retMax) * 100}%` }"></span></span></td>
            <td class="num">{{ pctOrNa(s.summary.volatility) }}</td>
            <td class="num">{{ pctOrNa(s.summary.max_drawdown) }}</td>
            <td class="num">{{ s.summary.applied }} / {{ s.summary.checks }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <p v-if="detailError" class="form-error" role="alert">{{ detailError }}</p>
    <template v-if="detail">
      <div class="detail" :aria-busy="loading">
        <h3>{{ seedText(detail.seed_krw) }} · {{ periodText(detail.check_months) }}마다 점검 ({{ detail.start }} ~ {{ detail.end }})</h3>
        <ValueChart
          :series="detail.series" :drawdowns="detail.drawdowns" :benchmark-label="bench.only"
          :sentiment="detail.sentiment" :marks="appliedDates(detail.checks)"
          :label="`시뮬레이션 평가액과 ${bench.label} 비교, 아래 칸은 같은 기간 시장 심리 지수`" />
        <p class="caption">{{ SIM_CHART_NOTE }}</p>
        <MetricsTable :summary="detail.summary" :benchmark-label="bench.label" caption="시뮬레이션과 벤치마크의 수익률·변동성·낙폭" />

        <h3>자산군 비율 변화</h3>
        <AllocationChart :series="detail.series" />

        <details class="checks">
          <summary>점검 기록 {{ detail.checks.length }}회 (최근 순)</summary>
          <p class="caption">{{ SIM_TRADES_NOTE }}</p>
          <ol>
            <li v-for="c in checks" :key="c.date">
              <p class="check-head">
                <strong>{{ c.date }}</strong>
                <span class="chip">{{ statusOf(c) }}</span>
                <span v-if="c.sentiment" class="muted">{{ sentimentZoneText(c.sentiment) }}</span>
              </p>
              <!-- 오류로 건너뛴 점검은 allocation의 값이 모두 null로 저장된다(engine.record) -->
              <template v-if="c.allocation?.applied">
                <p class="muted">적용 비율 {{ ratioText(c.allocation.applied) }}</p>
                <p v-if="c.applied" class="muted">조정 전 {{ ratioText(c.allocation.before) }} → 후 {{ ratioText(c.allocation.after) }}</p>
              </template>
              <ul v-if="c.applied && c.trades?.length" class="trades">
                <li v-for="t in c.trades" :key="`${t.market}:${t.symbol ?? t.cash_currency}`">
                  {{ tradeText(t) }}
                </li>
              </ul>
            </li>
          </ol>
        </details>
      </div>
    </template>
  </section>
</template>

<style scoped>
.sim > p { margin: 0; }
h3 { margin: var(--space-3) 0 0; font-size: var(--fs-md); }
.list tr { cursor: pointer; }
.list tr.on { background: var(--background); }
.bar-col { width: 18%; min-width: 5rem; }
.ret-track { display: block; height: 0.5rem; background: var(--track); overflow: hidden; }
.ret-bar { display: block; height: 100%; background: var(--compare); }
.ret-bar.on { background: var(--accent); }
.pick { all: unset; cursor: pointer; font-weight: 600; text-decoration: underline dotted; }
.pick:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.detail { display: flex; flex-direction: column; gap: var(--space-2); }
.detail[aria-busy='true'] { opacity: 0.6; }
.checks summary { cursor: pointer; font-weight: 600; }
.checks ol { list-style: none; margin: var(--space-2) 0 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.checks li p { margin: 0; }
.check-head { display: flex; gap: var(--space-2); align-items: center; flex-wrap: wrap; }
.trades { margin: var(--space-1) 0 0; padding-left: 1.1rem; font-size: var(--fs-sm); color: var(--text-muted); }
</style>
