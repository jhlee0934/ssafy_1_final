<script setup>
import { computed, ref } from 'vue'
import { BUILDER_TEXT, autoFillLabel, formatKrwKo, overBudgetText } from '../../copy.js'
import { shortName } from '../../stocks.js'
import { useBuilderStore } from '../../stores/builder.js'

// 처음 구성의 장바구니(명세서 5.2 mode=builder). 묶음을 옮겨 다녀도 늘 같은 자리에 보인다
defineProps({ phone: { type: Boolean, default: false } })
const emit = defineEmits(['open', 'done'])
const builder = useBuilderStore()

// 휴대폰은 목록 시트를 가리지 않게 접어 두고 누르면 담은 종목을 편다
const opened = ref(false)
const pct = computed(() => Math.min(100, (builder.allocatedStockKrw / (builder.budget.stock || 1)) * 100))
const label = (i) => shortName(i.name, i.market) || i.symbol
</script>

<template>
  <section class="cart" :class="{ phone }" aria-label="담은 종목">
    <div class="top">
      <dl>
        <div><dt>주식 예산</dt><dd>{{ formatKrwKo(builder.budget.stock) }}</dd></div>
        <div><dt>담은 금액</dt><dd>{{ formatKrwKo(builder.allocatedStockKrw) }}</dd></div>
        <div aria-live="polite"><dt>남은 예산</dt><dd>{{ formatKrwKo(builder.unallocatedStockKrw) }}</dd></div>
      </dl>
      <button type="button" class="button small done" @click="emit('done')">{{ BUILDER_TEXT.done }}</button>
    </div>
    <div class="gauge" aria-hidden="true"><span :class="{ over: builder.overStockKrw > 0 }" :style="{ width: `${pct}%` }"></span></div>
    <div class="acts">
      <button v-if="phone" type="button" class="button small secondary" :aria-expanded="opened" @click="opened = !opened">담은 종목 {{ builder.cart.length }}</button>
      <button type="button" class="button small secondary" :disabled="builder.filling || (builder.cart.length > 0 && !builder.unallocatedStockKrw)" @click="builder.autoFill()">
        {{ builder.filling ? BUILDER_TEXT.filling : autoFillLabel(builder.cart.length, builder.unallocatedStockKrw) }}
      </button>
      <button v-if="builder.cart.length" type="button" class="button small secondary" @click="builder.splitEvenly()">균등 배분</button>
      <button v-if="builder.overStockKrw" type="button" class="button small secondary" @click="builder.fitBudget()">주식 예산에 맞추기</button>
      <p class="msg" :class="{ bad: builder.error }" role="status">{{ builder.error ?? (builder.overStockKrw ? overBudgetText(builder.overStockKrw) : '') }}</p>
    </div>
    <ul v-if="!phone || opened" class="items" tabindex="0" aria-label="담은 종목과 수량">
      <li v-if="!builder.cart.length" class="none">{{ BUILDER_TEXT.cartEmpty }}</li>
      <li v-for="i in builder.cart" :key="i.key">
        <div class="who">
          <button type="button" class="name" @click="emit('open', i)">{{ label(i) }}</button>
          <span v-if="i.source === 'auto'" class="chip">자동 구성</span>
          <button type="button" class="drop" :aria-label="`${label(i)} 빼기`" @click="builder.remove(i.key)">×</button>
        </div>
        <p class="cap">1주 {{ formatKrwKo(i.price_krw) }}</p>
        <div class="qty">
          <button type="button" :aria-label="`${label(i)} 한 주 빼기`" :disabled="i.quantity <= 1" @click="builder.setQuantity(i.key, i.quantity - 1)">−</button>
          <input type="text" inputmode="numeric" :value="i.quantity" :aria-label="`${label(i)} 수량`" @change="builder.setQuantity(i.key, $event.target.value); $event.target.value = i.quantity" />
          <button type="button" :aria-label="`${label(i)} 한 주 더하기`" :disabled="i.quantity >= builder.maxQuantity(i)" @click="builder.setQuantity(i.key, i.quantity + 1)">+</button>
          <span class="sum">{{ formatKrwKo(i.price_krw * i.quantity) }}</span>
        </div>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.cart { display: flex; flex-direction: column; gap: 0.5rem; padding: 0.75rem 1rem; font-size: var(--fs-sm); }
.top { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2) var(--space-3); }
.done { flex: none; }
dl { display: flex; flex-wrap: wrap; gap: 0.125rem 1.25rem; margin: 0; }
dl div { display: flex; gap: 0.375rem; white-space: nowrap; }
dt { color: var(--text-muted); }
dd { margin: 0; font-weight: 700; font-variant-numeric: tabular-nums; }
.gauge { height: 5px; background: var(--track); border-radius: var(--radius-pill); overflow: hidden; }
.gauge span { display: block; height: 100%; background: var(--accent); border-radius: var(--radius-pill); transition: width var(--t-move) var(--ease-out), background-color var(--t-fade); }
.gauge .over { background: var(--danger); }
.acts { display: flex; flex-wrap: wrap; align-items: center; gap: 0.375rem; }
.msg { flex: 1; min-width: 8rem; margin: 0; color: var(--text-muted); }
.msg.bad { color: var(--danger); }
/* 담은 종목이 늘어도 바의 높이가 그대로여야 지도가 담을 때마다 다시 맞춰지지 않는다 */
.items { display: flex; gap: 0.5rem; margin: 0; padding: 0 0 0.25rem; min-height: 6.25rem; overflow-x: auto; list-style: none; }
/* 수량 칸 옆에 억대 금액까지 들어가는 폭 */
.items li { flex: none; width: 15rem; padding: 0.55rem 0.7rem; background: rgb(255 255 255 / 0.03); border: 1px solid var(--border); border-radius: var(--radius-md); }
.items .none { width: 100%; display: flex; align-items: center; border-style: dashed; color: var(--text-muted); }
.who { display: flex; align-items: center; gap: 0.375rem; }
.who .name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.who .chip { flex: none; }
.name, .drop { padding: 0; border: 0; background: none; color: var(--text); font: inherit; cursor: pointer; text-align: left; }
.name { font-weight: 600; }
.name:hover, .drop:hover { color: var(--accent); }
.drop { flex: none; min-width: 1.5rem; min-height: 1.5rem; text-align: center; }
.cap { margin: 0.125rem 0 0.375rem; color: var(--text-muted); }
.qty { display: flex; align-items: center; gap: 0.25rem; }
.qty button { width: 1.75rem; height: 1.75rem; flex: none; border: 1px solid var(--border-control); border-radius: var(--radius-xs); background: rgb(255 255 255 / 0.04); color: var(--text); font: inherit; cursor: pointer; transition: background-color 150ms, border-color 150ms; }
.qty button:hover:not(:disabled) { background: rgb(255 255 255 / 0.12); border-color: var(--border-strong); }
.qty button:disabled { opacity: 0.4; cursor: default; }
.qty input { width: 3.25rem; height: 1.75rem; border: 1px solid var(--border-control); border-radius: var(--radius-xs); background: rgb(3 5 10 / 0.55); color: var(--text); font: inherit; text-align: center; font-variant-numeric: tabular-nums; }
.sum { margin-left: auto; font-variant-numeric: tabular-nums; white-space: nowrap; }
.phone { padding: 0.625rem 1rem; }
.phone .msg:empty { display: none; }
.phone :is(.qty button, .drop, .button) { min-width: 2.75rem; min-height: 2.75rem; }
.phone .qty input { height: 2.75rem; }
.phone .items li { width: 17rem; }
</style>
