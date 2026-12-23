<script setup>
import SmoothFold from '../SmoothFold.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../../api.js'
import { CHECK_STATUS, NO_SIMULATION, SIM_CHART_NOTE, SIM_LIMIT_NOTE, SIM_TRADES_NOTE, benchmarkOf, periodText, ratioText, sentimentZoneText, simIntro, simLine, tradeText } from '../../copy.js'
import { latest } from '../../portfolio.js'
import { appliedDates, pickSim, profileSims, simChoices } from '../../performance.js'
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
const seed = ref(null)
const months = ref(null)
const detail = ref(null)
const detailError = ref(null)
const loading = ref(false)
const turn = latest()

const mine = computed(() => profileSims(sims.value, props.profile))
const checks = computed(() => (detail.value?.checks ?? []).slice().reverse())
const choices = computed(() => simChoices(mine.value))
const picked = computed(() => pickSim(mine.value, seed.value, months.value))
// 상세 watch는 id만 본다. 드롭다운 두 값이 어느 행을 가리키는지는 picked가 정한다
const selected = computed(() => picked.value?.id ?? null)

onMounted(async () => {
  try {
    sims.value = (await api(`/simulations?risk_profile=${props.profile}`)).results
    listed.value = true
    // 기본은 1,000만 원·6개월. 그 행이 없으면 선택지의 첫 값
    const { seeds, months: ms } = choices.value
    seed.value = seeds.includes(10000000) ? 10000000 : seeds[0] ?? null
    months.value = ms.includes(6) ? 6 : ms[0] ?? null
  } catch (e) {
    listError.value = e.detail ?? '시뮬레이션 목록을 받지 못했습니다.'
  }
})

// 시뮬레이션이나 벤치마크를 빠르게 바꿀 때 늦게 온 응답이 새 선택을 덮지 않게 한다
watch([selected, () => props.benchmark], async ([id, bench]) => {
  // 두 드롭다운이 없는 조합을 가리키면 이전 상세가 남아 고른 값과 어긋나므로 비운다
  if (!id) {
    // 앞선 요청이 늦게 와서 비운 상세를 다시 채우지 않게 차례를 넘긴다
    turn.next()
    loading.value = false
    detail.value = null
    return
  }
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

    <div v-if="mine.length" class="pickers">
      <label>
        <span class="caption">시작 금액</span>
        <select v-model.number="seed">
          <option v-for="s in choices.seeds" :key="s" :value="s">{{ seedText(s) }}</option>
        </select>
      </label>
      <label>
        <span class="caption">점검 주기</span>
        <select v-model.number="months">
          <option v-for="m in choices.months" :key="m" :value="m">{{ periodText(m) }}</option>
        </select>
      </label>
    </div>
    <p v-if="picked" class="line">{{ simLine(picked.summary) }}</p>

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

        <SmoothFold class="checks">
          <template #summary>점검 기록 {{ detail.checks.length }}회 (최근 순)</template>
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
        </SmoothFold>
      </div>
    </template>
  </section>
</template>

<style scoped>
.sim > p { margin: 0; }
.pickers { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.pickers label { display: flex; flex-direction: column; gap: var(--space-1); }
.line { font-weight: 600; }
h3 { margin: var(--space-3) 0 0; font-size: var(--fs-md); }
.detail { display: flex; flex-direction: column; gap: var(--space-2); }
.detail[aria-busy='true'] { opacity: 0.6; }
.checks ol { list-style: none; margin: var(--space-2) 0 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.checks li p { margin: 0; }
.check-head { display: flex; gap: var(--space-2); align-items: center; flex-wrap: wrap; }
.trades { margin: var(--space-1) 0 0; padding-left: 1.1rem; font-size: var(--fs-sm); color: var(--text-muted); }
</style>
