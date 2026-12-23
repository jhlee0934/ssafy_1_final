<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { ADD_OVER_CASH, NO_CASH, assetLabel } from '../../copy.js'
import { KRW_CASH, assetKey, toNumber } from '../../portfolio.js'
import { fetchQuotes } from '../../stores/builder.js'
import { usePortfolioStore } from '../../stores/portfolio.js'
import SearchBox from '../SearchBox.vue'

// 자산군 칸의 + 단추로 여는 추가 창(사용자 피드백 2026-12-21). 주식·채권은 검색해 고른 뒤 수량을, 현금은 원화·달러를 고른 뒤
// 금액을 받아 편집 표에 바로 더한다(2번 재계산 흐름). 평가한 포트폴리오면 총액이 그대로이게 원화 현금(빈 칸 포함)으로 담는다. 이미 있는 자산이면 새 행 대신 그 행 수량을 바꾼다
const props = defineProps({ group: { type: String, required: true } })
const emit = defineEmits(['done'])
const store = usePortfolioStore()

const TITLES = { stock: '주식 추가', bond: '채권 추가', cash: '현금 추가' }
// 주식 칸에는 주식과 (채권이 아닌) ETF가 함께 든다. 검색 구역(명세서 3.7)이 둘로 나뉘어 있어 고르게 한다
const zone = ref(props.group === 'bond' ? 'bond' : 'stock')
const currency = ref('KRW')
const picked = ref(null)
const amount = ref('')
const error = ref('')
const root = ref(null)
const amountInput = ref(null)

const item = computed(() => (props.group === 'cash' ? { cash_currency: currency.value } : picked.value))
const existing = computed(() => (item.value ? store.rows.find((r) => r.key === assetKey(item.value)) : null))
const unit = computed(() => (props.group !== 'cash' ? '주' : currency.value === 'KRW' ? '원' : '달러'))

onMounted(() => root.value?.querySelector('input')?.focus())

async function onPick(found) {
  picked.value = found
  error.value = ''
  amount.value = ''
  await nextTick()
  amountInput.value?.focus()
}

const busy = ref(false)
async function add() {
  const n = toNumber(amount.value)
  if (!item.value) return
  if (!(n > 0)) {
    error.value = props.group === 'cash' ? '금액을 넣어 주세요.' : '수량을 넣어 주세요.'
    return
  }
  if (props.group === 'cash' || !store.result) {
    if (existing.value) store.update(existing.value.key, { quantity: String(n) })
    else store.add({ ...item.value, quantity: n })
    return emit('done')
  }
  const wanted = item.value
  busy.value = true
  let price = null
  try {
    price = (await fetchQuotes([wanted]))[0]?.price_krw ?? null
  } catch { /* 아래에서 시세가 없을 때와 같이 알린다 */ }
  busy.value = false
  // 시세를 기다리는 동안 다른 종목으로 바꿨다
  if (item.value !== wanted) return
  if (!price) {
    error.value = '시세를 받지 못했습니다. 잠시 뒤 다시 해 주세요.'
    return
  }
  const from = toNumber(existing.value?.quantity) ?? 0
  const cash = toNumber(store.rows.find((r) => r.key === KRW_CASH)?.quantity) ?? 0
  // 소수 주를 가졌으면 내림이 가진 수량보다 작아질 수 있다
  const max = Math.max(from, Math.floor(from + cash / price))
  if (n > from && (n - from) * price > cash) {
    error.value = max > from ? ADD_OVER_CASH : NO_CASH
    amount.value = max > 0 ? String(max) : ''
    return
  }
  store.buy(wanted, n, price)
  emit('done')
}
</script>

<template>
  <div ref="root" class="add-pop" role="dialog" :aria-label="TITLES[group]">
    <p class="pop-name">{{ TITLES[group] }}</p>
    <template v-if="group === 'cash'">
      <div v-slide class="seg" role="group" aria-label="통화">
        <button type="button" :aria-pressed="currency === 'KRW'" @click="currency = 'KRW'">원화</button>
        <button type="button" :aria-pressed="currency === 'USD'" @click="currency = 'USD'">달러</button>
      </div>
    </template>
    <template v-else-if="!picked">
      <div v-if="group === 'stock'" v-slide class="seg" role="group" aria-label="찾을 종류">
        <button type="button" :aria-pressed="zone === 'stock'" @click="zone = 'stock'">주식</button>
        <button type="button" :aria-pressed="zone === 'etf'" @click="zone = 'etf'">ETF</button>
      </div>
      <SearchBox :key="zone" :zone="zone" :placeholder="zone === 'bond' ? '채권 ETF 검색' : zone === 'etf' ? 'ETF 검색' : '주식 검색'" :label="TITLES[group]" @select="onPick" />
    </template>
    <p v-else class="picked">{{ assetLabel(picked) }} <span class="code">{{ picked.symbol }}</span>
      <button type="button" class="link inline" @click="picked = null">다시 찾기</button></p>

    <form v-if="item" class="qty" @submit.prevent="add">
      <label>
        <span>{{ group === 'cash' ? '금액' : '수량' }}</span>
        <input ref="amountInput" v-model="amount" type="text" inputmode="decimal" autocomplete="off" />
        <span>{{ unit }}</span>
      </label>
      <button type="submit" class="button small" :disabled="busy">{{ existing ? '바꾸기' : '추가' }}</button>
    </form>
    <p v-if="existing" class="caption">이미 {{ existing.quantity }}{{ unit }} 있습니다. 넣은 값으로 바꿉니다.</p>
    <p v-if="error" class="form-error" role="alert">{{ error }}</p>
    <div class="pop-actions">
      <button type="button" class="button secondary small" @click="emit('done')">닫기</button>
    </div>
  </div>
</template>

<style scoped>
.add-pop { display: flex; flex-direction: column; gap: var(--space-2); }
/* 세로 flex가 단추 묶음을 창 폭만큼 늘리지 않게 한다 */
.add-pop > .seg { align-self: flex-start; }
.pop-name { margin: 0; font-weight: 700; }
.picked { margin: 0; font-weight: 600; }
.code { margin-left: 0.25rem; font-weight: 400; color: var(--text-muted); }
.qty { display: flex; align-items: center; gap: var(--space-2); }
.qty label { display: flex; align-items: center; gap: var(--space-2); }
.qty input { width: 8rem; min-height: 2rem; padding: 0.25rem 0.5rem; border: 1px solid var(--border-control); border-radius: var(--radius-sm); background: var(--surface); color: var(--text); font: inherit; font-variant-numeric: tabular-nums; }
.qty input:focus-visible { border-color: var(--accent); box-shadow: var(--shadow-focus); outline: none; }
.pop-actions { display: flex; justify-content: flex-end; }
</style>
