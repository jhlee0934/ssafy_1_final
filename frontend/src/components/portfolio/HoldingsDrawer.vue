<script setup>
import { computed, nextTick, ref } from 'vue'
import { FALLBACK_NOTE, RESTORE_LABEL, RESTORE_SHORT, ROW_ADDED, ROW_REMOVED, SAFE_HIGH_VOL_NOTE, UNDO_LABEL, assetLabel, formatKrw, formatPct, formatUsd, priceFieldLabel, riskyRowText, savedValueText } from '../../copy.js'
import { assetKey, rowChanges } from '../../portfolio.js'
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
// 저장 전까지 무엇이 바뀌었는지(명세서 5.3 1번). 뺀 행은 구역 안에 남겨 되살릴 수 있게 한다
const changes = computed(() => rowChanges(store.rows, store.saved))
const removedIn = (zone) => changes.value.removed.filter((r) => r.zone === zone)
const before = (key, field) => changes.value.fields[key]?.[field]
// 막힌 되살리기(null)는 옮겨 갈 행이 없다. 누른 단추에 초점을 둔다
function onRestore(item) {
  const key = store.restore(item)
  if (key) focusRow(key)
}
// '저장값 → 지금값' 옆 되돌리기: 그 칸만 저장값으로 돌린다(서랍 전체 되돌리기는 주 화면 '바뀐 값'에 있다)
// 수량은 트리맵에서 끌어 바꾼 것일 수 있어 그때 현금과 주고받은 돈까지 되돌린다(store.restore)
const undo = (key, field) => (field === 'quantity' ? store.restore(store.saved.find((r) => r.key === key)) : store.update(key, { [field]: before(key, field) }))
// 미국 종목은 평가 응답의 종가(달러)×수량을 함께 적는다
const usd = (a) => (a?.currency === 'USD' && a.price != null ? formatUsd(a.price * a.quantity) : null)

// 종목을 더하면 그 행의 수량 칸으로 옮겨 바로 수량을 넣게 한다(이미 있는 종목이면 그 행)
async function focusRow(key) {
  await nextTick()
  dialog.value?.querySelector(`input[data-qty="${CSS.escape(key)}"]`)?.focus()
}
const onAdd = (item) => focusRow(store.add(item))
const onAddCash = (currency) => focusRow(store.addCash(currency))

// 주 화면이 열림 여부로 안내 줄을 감추므로 반응형으로 둔다(dialog.open은 반응형이 아니다). Esc·바깥 누르기도 close 이벤트로 끝난다
const opened = ref(false)
// key를 주면 그 행의 수량 칸으로 옮긴다. 이미 열려 있으면 showModal이 오류를 내므로 다시 열지 않는다
function open(key) {
  if (!dialog.value) return
  if (!dialog.value.open) dialog.value.showModal()
  opened.value = true
  if (key) focusRow(key)
}
defineExpose({ open, opened })
// 바깥(뒤 화면 막) 누르면 닫는다. 서랍 안을 누른 것은 target이 dialog가 아니다
const onBackdrop = (e) => { if (e.target === dialog.value) dialog.value.close() }
</script>

<template>
  <dialog ref="dialog" class="drawer" aria-labelledby="drawer-title" @click="onBackdrop" @close="opened = false">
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
            <SearchBox v-if="z.zone !== 'cash'" :zone="z.zone" :placeholder="z.placeholder" :label="`${z.title} 구역에 종목 추가`" @select="onAdd" />
            <div v-else class="cash-buttons">
              <button v-for="c in CASH" v-show="!hasCash(c.currency)" :key="c.currency" type="button" class="button secondary small"
                @click="onAddCash(c.currency)">{{ c.label }} 추가</button>
            </div>
            <ul v-if="byZone[z.zone].length || removedIn(z.zone).length" class="rows">
              <li v-for="r in byZone[z.zone]" :key="r.key" class="row">
                <div class="row-head">
                  <span class="asset"><span class="asset-name">{{ assetLabel(r) }}</span><span v-if="!r.cash_currency" class="code">{{ r.symbol }}</span></span>
                  <span class="value caption">
                    <template v-if="evaluated[r.key]">{{ formatKrw(evaluated[r.key].value_krw) }}<template v-if="usd(evaluated[r.key])"> ({{ usd(evaluated[r.key]) }})</template> · {{ formatPct(evaluated[r.key].weight) }}</template>
                  </span>
                  <button type="button" class="remove" :aria-label="`${assetLabel(r)} 빼기`" @click="store.remove(r.key)">빼기</button>
                </div>
                <span v-if="changes.added.has(r.key)" class="tag">{{ ROW_ADDED }}</span>
                <span v-if="evaluated[r.key]?.risky" class="risky">{{ riskyRowText(evaluated[r.key].risky) }}</span>
                <span v-for="n in notes(evaluated[r.key])" :key="n" class="note">{{ n }}</span>
                <span v-if="rowError(r.key)" class="error" role="alert">{{ rowError(r.key) }}</span>
                <span v-if="store.restoreShort === r.key" class="error" role="alert">{{ RESTORE_SHORT }}</span>
                <div class="fields">
                  <label>{{ r.cash_currency ? '금액' : '수량' }}
                    <input :value="r.quantity" :data-qty="r.key" :aria-label="r.cash_currency ? '금액' : '수량'" inputmode="decimal" :aria-invalid="!!err(r.key, 'quantity')"
                      @input="store.update(r.key, { quantity: $event.target.value })" />
                    <span v-if="before(r.key, 'quantity') !== undefined" class="was">{{ savedValueText(before(r.key, 'quantity'), r.quantity) }}
                      <button type="button" class="undo" :aria-label="`${assetLabel(r)} ${(r.cash_currency ? '금액' : '수량')} 되돌리기`" @click="undo(r.key, 'quantity')">{{ UNDO_LABEL }}</button></span>
                    <span v-if="err(r.key, 'quantity')" class="error">{{ err(r.key, 'quantity') }}</span>
                  </label>
                  <template v-if="!r.cash_currency">
                    <label>{{ priceFieldLabel('평균단가', r) }}
                      <input :value="r.avg_price" :aria-label="priceFieldLabel('평균단가', r)" inputmode="decimal" @input="store.update(r.key, { avg_price: $event.target.value })" />
                      <span v-if="before(r.key, 'avg_price') !== undefined" class="was">{{ savedValueText(before(r.key, 'avg_price'), r.avg_price) }}
                      <button type="button" class="undo" :aria-label="`${assetLabel(r)} 평균단가 되돌리기`" @click="undo(r.key, 'avg_price')">{{ UNDO_LABEL }}</button></span>
                      <span v-if="err(r.key, 'avg_price')" class="error">{{ err(r.key, 'avg_price') }}</span>
                    </label>
                    <label>{{ priceFieldLabel('손절선', r) }}
                      <input :value="r.stop_price" :aria-label="priceFieldLabel('손절선', r)" inputmode="decimal" @input="store.update(r.key, { stop_price: $event.target.value })" />
                      <span v-if="before(r.key, 'stop_price') !== undefined" class="was">{{ savedValueText(before(r.key, 'stop_price'), r.stop_price) }}
                      <button type="button" class="undo" :aria-label="`${assetLabel(r)} 손절선 되돌리기`" @click="undo(r.key, 'stop_price')">{{ UNDO_LABEL }}</button></span>
                      <span v-if="err(r.key, 'stop_price')" class="error">{{ err(r.key, 'stop_price') }}</span>
                    </label>
                  </template>
                </div>
              </li>
              <li v-for="r in removedIn(z.zone)" :key="`removed-${r.key}`" class="row removed">
                <div class="row-head">
                  <span class="asset"><span class="asset-name">{{ assetLabel(r) }}</span><span class="tag">{{ ROW_REMOVED }}</span></span>
                  <span></span>
                  <button type="button" class="remove restore" :aria-label="`${assetLabel(r)} ${RESTORE_LABEL}`" @click="onRestore(r)">{{ RESTORE_LABEL }}</button>
                </div>
                <span v-if="store.restoreShort === r.key" class="error" role="alert">{{ RESTORE_SHORT }}</span>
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
  border: 0; border-left: 1px solid var(--border-control); background: var(--background); color: var(--text);
}
.panel { display: flex; flex-direction: column; height: 100%; }
.top { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-3); padding: 1.125rem 1.375rem; border-bottom: 1px solid var(--border); }
.top h2 { margin: 0; }
.label { margin: 0; font-size: var(--fs-sm); font-weight: 600; letter-spacing: 0.04em; color: var(--text-muted); }
/* 마지막 구역(현금)이 아래 저장 띠에 바로 붙어 겹쳐 보이지 않게 한 줄 높이를 비운다. 탭으로 옮긴 칸도 띠 밑에 깔리지 않게 scroll-padding을 둔다 */
.body { flex: 1; min-height: 0; overflow-y: auto; padding: 0 1.375rem 3rem; scroll-padding-bottom: 3rem; }
.zone { display: grid; grid-template-columns: 4px minmax(0, 1fr); gap: 0 0.875rem; margin-top: 1.25rem; }
.band { align-self: stretch; border-radius: var(--radius-pill); }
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
  width: 100%; min-height: 2.125rem; padding: 0.3rem 0.55rem; border: 1px solid var(--border-control); border-radius: var(--radius-sm); background: var(--surface);
  font: inherit; font-size: var(--fs-md); color: var(--text); font-variant-numeric: tabular-nums; text-align: right;
  transition: border-color 150ms, box-shadow 150ms;
}
.fields input:hover { border-color: var(--border-strong); }
.fields input:focus { border-color: var(--accent); box-shadow: var(--shadow-focus); outline: none; }
.fields input[aria-invalid='true'] { border-color: var(--danger); }
.note, .was { font-size: var(--fs-sm); color: var(--text-muted); }
.was { display: flex; flex-wrap: wrap; gap: 0 var(--space-1); align-items: baseline; }
.undo { border: 0; padding: 0; background: transparent; color: var(--text-muted); font: inherit; text-decoration: underline; cursor: pointer; }
.undo:hover { color: var(--text); }
.risky { font-size: var(--fs-sm); color: var(--danger); }
.tag { font-size: var(--fs-sm); color: var(--text-muted); font-weight: 400; }
.removed .asset-name { color: var(--text-muted); text-decoration: line-through; }
.error { display: block; font-size: var(--fs-sm); color: var(--danger); }
.remove { min-height: 2rem; border: 0; background: transparent; color: var(--text-muted); font: inherit; font-size: var(--fs-sm); cursor: pointer; padding: 0 var(--space-1); transition: color 150ms; }
.remove:hover { color: var(--danger); }
/* 되살리기는 빼기와 반대 뜻이라 빨강으로 바꾸지 않는다 */
.restore:hover { color: var(--text); }
.foot { display: flex; justify-content: space-between; align-items: center; gap: var(--space-3); flex: none; padding: 0.875rem 1.375rem; border-top: 1px solid var(--border); background: var(--background); }
@media (max-width: 48rem) {
  .fields input { min-height: 2.75rem; }
  .remove { min-height: 2.75rem; }
}
</style>
