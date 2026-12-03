<script setup>
import { computed } from 'vue'
import { FALLBACK_NOTE, SAFE_HIGH_VOL_NOTE, assetLabel, formatKrw, formatPct } from '../../copy.js'
import { assetKey } from '../../portfolio.js'
import { usePortfolioStore } from '../../stores/portfolio.js'
import SearchBox from '../SearchBox.vue'

const store = usePortfolioStore()

// 명세서 5.3: 주식·채권·ETF·현금 4구역. 채권 구역 검색은 채권 ETF만 나온다
const ZONES = [
  { zone: 'stock', title: '주식', placeholder: '주식 검색' },
  { zone: 'bond', title: '채권', placeholder: '채권 ETF 검색' },
  { zone: 'etf', title: 'ETF', placeholder: 'ETF 검색' },
  { zone: 'cash', title: '현금' },
]
const CASH = [{ currency: 'KRW', label: '원화 현금' }, { currency: 'USD', label: '달러 현금' }]

const byZone = computed(() => Object.fromEntries(ZONES.map((z) => [z.zone, store.rows.filter((r) => r.zone === z.zone)])))
const evaluated = computed(() => Object.fromEntries((store.result?.assets ?? []).map((a) => [assetKey(a), a])))
const hasCash = (currency) => store.rows.some((r) => r.cash_currency === currency)
const err = (key, field) => store.rowErrors[key]?.[field]?.[0]
const rowError = (key) => {
  const e = store.rowErrors[key]
  if (!e) return null
  // 종목 자체 오류(없는 종목, 시세 없음, 중복)는 종목 칸 아래에 쓴다
  return e.symbol?.[0] ?? e.cash_currency?.[0] ?? e.non_field_errors?.[0] ?? null
}
const notes = (a) => [a?.fallback && FALLBACK_NOTE, a?.risk_bucket === 'safe' && a.sigma > 0.1 && SAFE_HIGH_VOL_NOTE].filter(Boolean)
</script>

<template>
  <div class="editor">
    <section v-for="z in ZONES" :key="z.zone" class="zone" :aria-labelledby="`zone-${z.zone}`">
      <header class="zone-head">
        <h2 :id="`zone-${z.zone}`">{{ z.title }} <span class="count">{{ byZone[z.zone].length }}</span></h2>
        <SearchBox v-if="z.zone !== 'cash'" class="zone-search" :zone="z.zone" :placeholder="z.placeholder"
          :label="`${z.title} 구역에 종목 추가`" @select="store.add" />
        <div v-else class="cash-buttons">
          <button v-for="c in CASH" v-show="!hasCash(c.currency)" :key="c.currency" type="button" class="button secondary small"
            @click="store.addCash(c.currency)">{{ c.label }} 추가</button>
        </div>
      </header>

      <table v-if="byZone[z.zone].length" class="rows">
        <thead>
          <tr v-if="z.zone !== 'cash'">
            <th scope="col">종목</th><th scope="col">수량</th><th scope="col">평균단가</th><th scope="col">손절선</th>
            <th scope="col" class="num">평가액</th><th scope="col" class="num">비중</th><th scope="col"><span class="sr">삭제</span></th>
          </tr>
          <tr v-else>
            <th scope="col">통화</th><th scope="col">금액</th><th scope="col" colspan="2"></th>
            <th scope="col" class="num">평가액</th><th scope="col" class="num">비중</th><th scope="col"><span class="sr">삭제</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in byZone[z.zone]" :key="r.key">
            <th scope="row" class="asset">
              <span class="asset-name">{{ assetLabel(r) }}</span>
              <span v-if="!r.cash_currency" class="asset-code">{{ r.symbol }}</span>
              <span v-for="n in notes(evaluated[r.key])" :key="n" class="note">{{ n }}</span>
              <span v-if="rowError(r.key)" class="error" role="alert">{{ rowError(r.key) }}</span>
            </th>
            <td>
              <input :value="r.quantity" inputmode="decimal" :aria-label="`${assetLabel(r)} ${r.cash_currency ? '금액' : '수량'}`"
                :aria-invalid="!!err(r.key, 'quantity')" @input="store.update(r.key, { quantity: $event.target.value })" />
              <span v-if="err(r.key, 'quantity')" class="error">{{ err(r.key, 'quantity') }}</span>
            </td>
            <template v-if="!r.cash_currency">
              <td>
                <input :value="r.avg_price" inputmode="decimal" :aria-label="`${assetLabel(r)} 평균단가`" @input="store.update(r.key, { avg_price: $event.target.value })" />
                <span v-if="err(r.key, 'avg_price')" class="error">{{ err(r.key, 'avg_price') }}</span>
              </td>
              <td>
                <input :value="r.stop_price" inputmode="decimal" :aria-label="`${assetLabel(r)} 손절선`" @input="store.update(r.key, { stop_price: $event.target.value })" />
                <span v-if="err(r.key, 'stop_price')" class="error">{{ err(r.key, 'stop_price') }}</span>
              </td>
            </template>
            <td v-else colspan="2"></td>
            <td class="num">{{ evaluated[r.key] ? formatKrw(evaluated[r.key].value_krw) : '-' }}</td>
            <td class="num">{{ evaluated[r.key] ? formatPct(evaluated[r.key].weight) : '-' }}</td>
            <td><button type="button" class="remove" :aria-label="`${assetLabel(r)} 빼기`" @click="store.remove(r.key)">✕</button></td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<style scoped>
.editor { display: flex; flex-direction: column; gap: 1rem; }
.zone { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1rem; }
.zone-head { display: flex; align-items: center; gap: 1rem; flex-wrap: wrap; }
.zone-head h2 { font-size: 1rem; margin: 0; min-width: 4.5rem; }
.count { color: var(--text-muted); font-weight: 400; font-size: 0.85rem; }
.zone-search { flex: 1; min-width: 14rem; max-width: 24rem; }
.cash-buttons { display: flex; gap: 0.5rem; }
.button.small { padding: 0.35rem 0.75rem; font-size: 0.85rem; }
.rows { width: 100%; border-collapse: collapse; margin-top: 0.75rem; font-size: 0.9rem; }
.rows th, .rows td { padding: 0.4rem 0.5rem; text-align: left; vertical-align: top; border-top: 1px solid var(--border); }
.rows thead th { border-top: 0; font-weight: 500; color: var(--text-muted); font-size: 0.8rem; }
.rows .num { text-align: right; white-space: nowrap; }
.asset { font-weight: 400; display: flex; flex-direction: column; gap: 0.15rem; min-width: 10rem; }
.asset-name { font-weight: 600; }
.asset-code { font-size: 0.75rem; color: var(--text-muted); }
.note { font-size: 0.75rem; color: var(--grade-4); }
.rows input {
  width: 7.5rem; padding: 0.3rem 0.5rem; border: 1px solid var(--border); border-radius: 6px; font: inherit;
  font-variant-numeric: tabular-nums; text-align: right;
}
.rows input[aria-invalid='true'] { border-color: var(--grade-5); }
.rows input:focus-visible, .remove:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
.error { display: block; font-size: 0.75rem; color: var(--grade-5); margin-top: 0.2rem; }
.remove { border: 0; background: transparent; color: var(--text-muted); cursor: pointer; padding: 0.3rem 0.5rem; border-radius: 6px; }
.remove:hover { background: var(--background); color: var(--text); }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
</style>
