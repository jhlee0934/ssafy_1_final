<script setup>
import { computed, ref } from 'vue'
import { FALLBACK_NOTE, SAFE_HIGH_VOL_NOTE, assetLabel, formatKrw, formatPct } from '../../copy.js'
import { assetKey } from '../../portfolio.js'
import { usePortfolioStore } from '../../stores/portfolio.js'
import SearchBox from '../SearchBox.vue'

// 보유 종목 편집 서랍(2차 개편). 주 화면은 그림만 두고 숫자 편집은 오른쪽 서랍에서 한다. 처음에는 닫혀 있다.
// <dialog>를 모달로 열어 초점 가두기·Esc 닫기·뒤 화면 비활성을 브라우저에 맡긴다
const store = usePortfolioStore()
const dialog = ref(null)

// 명세서 5.3: 주식·채권·ETF·현금 4구역. 채권 구역 검색은 채권 ETF만 나온다. 띠 색은 자산군 진하기(ETF는 회색)
const ZONES = [
  { zone: 'stock', title: '주식', placeholder: '주식 검색', band: 'var(--asset-stock)' },
  { zone: 'bond', title: '채권', placeholder: '채권 ETF 검색', band: 'var(--asset-bond)' },
  { zone: 'etf', title: 'ETF', placeholder: 'ETF 검색', band: 'var(--compare)' },
  { zone: 'cash', title: '현금', band: 'var(--asset-cash)' },
]
const CASH = [{ currency: 'KRW', label: '원화 현금' }, { currency: 'USD', label: '달러 현금' }]

const byZone = computed(() => Object.fromEntries(ZONES.map((z) => [z.zone, store.rows.filter((r) => r.zone === z.zone)])))
const evaluated = computed(() => Object.fromEntries((store.result?.assets ?? []).map((a) => [assetKey(a), a])))
const hasCash = (currency) => store.rows.some((r) => r.cash_currency === currency)
const err = (key, field) => store.rowErrors[key]?.[field]?.[0]
const rowError = (key) => {
  const e = store.rowErrors[key]
  if (!e) return null
  // 종목 자체 오류(없는 종목, 시세 없음, 중복)는 종목 이름 아래에 쓴다
  return e.symbol?.[0] ?? e.cash_currency?.[0] ?? e.non_field_errors?.[0] ?? null
}
const notes = (a) => [a?.fallback && FALLBACK_NOTE, a?.risk_bucket === 'safe' && a.sigma > 0.1 && SAFE_HIGH_VOL_NOTE].filter(Boolean)

defineExpose({ open: () => dialog.value?.showModal() })
// 바깥(뒤 화면 막) 누르면 닫는다. 서랍 안을 누른 것은 target이 dialog가 아니다
const onBackdrop = (e) => { if (e.target === dialog.value) dialog.value.close() }
</script>

<template>
  <dialog ref="dialog" class="drawer" aria-labelledby="drawer-title" @click="onBackdrop">
    <div class="panel">
      <header class="top">
        <div>
          <p class="label">{{ store.current?.name ?? '기본 포트폴리오' }}</p>
          <h2 id="drawer-title">보유 종목 편집</h2>
        </div>
        <button type="button" class="button secondary small" @click="dialog.close()">닫기</button>
      </header>

      <div class="body">
        <section v-for="z in ZONES" :key="z.zone" class="zone" :aria-labelledby="`zone-${z.zone}`">
          <span class="band" :style="{ background: z.band }" aria-hidden="true"></span>
          <div class="zone-main">
            <header class="zone-head">
              <h3 :id="`zone-${z.zone}`">{{ z.title }} <span class="count">{{ byZone[z.zone].length }}</span></h3>
            </header>
            <SearchBox v-if="z.zone !== 'cash'" :zone="z.zone" :placeholder="z.placeholder" :label="`${z.title} 구역에 종목 추가`" @select="store.add" />
            <div v-else class="cash-buttons">
              <button v-for="c in CASH" v-show="!hasCash(c.currency)" :key="c.currency" type="button" class="button secondary small"
                @click="store.addCash(c.currency)">{{ c.label }} 추가</button>
            </div>
            <ul v-if="byZone[z.zone].length" class="rows">
              <li v-for="r in byZone[z.zone]" :key="r.key" class="row">
                <div class="row-head">
                  <span class="asset"><span class="asset-name">{{ assetLabel(r) }}</span><span v-if="!r.cash_currency" class="code">{{ r.symbol }}</span></span>
                  <span class="value caption">
                    <template v-if="evaluated[r.key]">{{ formatKrw(evaluated[r.key].value_krw) }} · {{ formatPct(evaluated[r.key].weight) }}</template>
                  </span>
                  <button type="button" class="remove" :aria-label="`${assetLabel(r)} 빼기`" @click="store.remove(r.key)">빼기</button>
                </div>
                <span v-for="n in notes(evaluated[r.key])" :key="n" class="note">{{ n }}</span>
                <span v-if="rowError(r.key)" class="error" role="alert">{{ rowError(r.key) }}</span>
                <div class="fields">
                  <label>{{ r.cash_currency ? '금액' : '수량' }}
                    <input :value="r.quantity" inputmode="decimal" :aria-invalid="!!err(r.key, 'quantity')"
                      @input="store.update(r.key, { quantity: $event.target.value })" />
                    <span v-if="err(r.key, 'quantity')" class="error">{{ err(r.key, 'quantity') }}</span>
                  </label>
                  <template v-if="!r.cash_currency">
                    <label>평균단가
                      <input :value="r.avg_price" inputmode="decimal" @input="store.update(r.key, { avg_price: $event.target.value })" />
                      <span v-if="err(r.key, 'avg_price')" class="error">{{ err(r.key, 'avg_price') }}</span>
                    </label>
                    <label>손절선
                      <input :value="r.stop_price" inputmode="decimal" @input="store.update(r.key, { stop_price: $event.target.value })" />
                      <span v-if="err(r.key, 'stop_price')" class="error">{{ err(r.key, 'stop_price') }}</span>
                    </label>
                  </template>
                </div>
              </li>
            </ul>
          </div>
        </section>
      </div>

      <footer class="foot">
        <span class="caption">{{ store.dirty ? '저장하지 않은 변경이 있습니다' : '바꾸면 바로 다시 계산합니다' }}</span>
        <button type="button" class="button" :disabled="!store.dirty || !store.canSave || store.saving" @click="store.save()">
          {{ store.saving ? '저장 중' : '저장' }}
        </button>
      </footer>
    </div>
  </dialog>
</template>

<style scoped>
/* 오른쪽 끝에 붙은 높이 전체의 판. 바깥은 옅게만 덮어 뒤 화면의 숫자가 바뀌는 것을 보며 고친다 */
.drawer {
  margin: 0 0 0 auto; padding: 0; width: min(30rem, 100vw); max-width: 100vw; height: 100dvh; max-height: 100dvh;
  border: 0; border-left: 1px solid var(--ink); background: var(--surface); color: var(--text);
}
.drawer::backdrop { background: rgb(10 13 20 / 0.18); }
.panel { display: flex; flex-direction: column; height: 100%; }
.top { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-3); padding: 1.125rem 1.375rem; border-bottom: 1px solid var(--ink); }
.top h2 { margin: 0; }
.label { margin: 0; font-size: var(--fs-sm); font-weight: 600; letter-spacing: 0.04em; color: var(--text-muted); }
.body { flex: 1; overflow-y: auto; padding: 0 1.375rem var(--space-4); }
.zone { display: grid; grid-template-columns: 4px minmax(0, 1fr); gap: 0 0.875rem; margin-top: 1.25rem; }
.band { align-self: stretch; }
.zone-main { display: flex; flex-direction: column; gap: var(--space-2); min-width: 0; }
.zone-head h3 { margin: 0; font-size: var(--fs-md); }
.count { color: var(--text-muted); font-weight: 400; }
.cash-buttons { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.rows { margin: 0; padding: 0; list-style: none; border-top: 1px solid var(--border); }
.row { display: flex; flex-direction: column; gap: var(--space-1); padding: 0.625rem 0; border-bottom: 1px solid var(--border); }
.row-head { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; gap: var(--space-2); align-items: baseline; }
.asset { display: flex; gap: var(--space-2); align-items: baseline; min-width: 0; }
.asset-name { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.code { font-size: var(--fs-sm); color: var(--text-muted); }
.value { white-space: nowrap; font-variant-numeric: tabular-nums; }
.fields { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-2); }
.fields label { display: flex; flex-direction: column; gap: 0.125rem; font-size: var(--fs-sm); color: var(--text-muted); min-width: 0; }
.fields input {
  width: 100%; min-height: 2rem; padding: 0.3rem 0.5rem; border: 1px solid var(--border); font: inherit; font-size: var(--fs-md);
  color: var(--text); font-variant-numeric: tabular-nums; text-align: right;
}
.fields input:focus { border-color: var(--ink); }
.fields input[aria-invalid='true'] { border-color: var(--danger); }
.note { font-size: var(--fs-sm); color: var(--text-muted); }
.error { display: block; font-size: var(--fs-sm); color: var(--danger); }
.remove { min-height: 2rem; border: 0; background: transparent; color: var(--text-muted); font: inherit; font-size: var(--fs-sm); cursor: pointer; padding: 0 var(--space-1); transition: color 150ms; }
.remove:hover { color: var(--danger); }
.foot { display: flex; justify-content: space-between; align-items: center; gap: var(--space-3); padding: 0.875rem 1.375rem; border-top: 1px solid var(--ink); }
@media (max-width: 48rem) {
  .fields input { min-height: 2.75rem; }
  .remove { min-height: 2.75rem; }
}
</style>
