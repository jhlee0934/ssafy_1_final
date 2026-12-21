<script setup>
import { computed } from 'vue'
import { CHANGE_LABELS, CHANGE_NOTE, formatDiff, formatKrw, formatPct, formatQuantity } from '../../copy.js'
import { changeRows, editedKeys } from '../../portfolio.js'
import { usePortfolioStore } from '../../stores/portfolio.js'

// 트리맵 아래 '바뀐 값'(2차 개편). 저장본 평가와 지금 평가를 견줘 늘어난 값은 빨강, 줄어든 값은 파랑으로 부호와 함께 쓴다.
// 저장하지 않은 변경이 있으면 보인다. 표는 처음에 접어 두고 펼치면 보인다(사용자 피드백 2026-12-21: 트리맵 왼쪽 위
// 단추로 저장본과 견주는 것이 먼저다). 되돌리기는 트리맵 왼쪽 위 아이콘, 저장은 머리말 아이콘이다. 다시 계산 중이면 지난 숫자를 흐리게 둔다
const store = usePortfolioStore()

const rows = computed(() => {
  if (!store.dirty || !store.savedResult || !store.result) return []
  return changeRows(store.savedResult, store.result, editedKeys(store.saved, store.rows), store.saved, store.rows)
})
const value = (kind, v) => {
  if (kind === 'krw') return formatKrw(v)
  if (kind === 'pct') return formatPct(v)
  if (kind === 'usd') return `$${formatQuantity(v)}`
  if (kind === 'qty') return `${formatQuantity(v)}주`
  // 실효 종목 수는 한 번 끌기로 0.1보다 적게 바뀌는 일이 많아 둘째 자리까지 쓴다
  return `${v.toFixed(2)}개`
}
const delta = (r) => {
  const d = r.after - r.before
  if (r.kind === 'qty' || r.kind === 'usd') {
    if (d === 0) return { sign: '', text: '' }
    const t = r.kind === 'qty' ? `${formatQuantity(Math.abs(d))}주` : `$${formatQuantity(Math.abs(d))}`
    return { sign: d > 0 ? '+' : '−', text: t }
  }
  return formatDiff(d, r.kind === 'krw' ? 'krw' : r.kind === 'pct' ? 'pct' : 'num')
}
const label = (r) => (r.name ? `${r.name} ${CHANGE_LABELS[r.metric]}` : CHANGE_LABELS[r.metric])
const shown = computed(() => rows.value.map((r) => ({ ...r, label: label(r), d: delta(r) })).filter((r) => !r.name || r.d.text))
</script>

<template>
  <section v-if="shown.length" class="changes" :class="{ stale: store.evaluating }" aria-labelledby="changes-title" aria-live="polite">
    <details>
      <summary><h3 id="changes-title">변경 상세표</h3></summary>
      <p class="caption">{{ CHANGE_NOTE }}</p>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr><th scope="col"><span class="sr-only">항목</span></th><th scope="col" class="num">저장본</th><th scope="col" class="num">지금</th><th scope="col" class="num">차이</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in shown" :key="r.key">
            <th scope="row">{{ r.label }}</th>
            <td class="num muted-cell">{{ value(r.kind, r.before) }}</td>
            <td class="num strong">{{ value(r.kind, r.after) }}</td>
            <td class="num strong" :class="{ rise: r.d.sign === '+', fall: r.d.sign === '−' }">{{ r.d.text ? `${r.d.sign}${r.d.text}` : '0' }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    </details>
  </section>
</template>

<style scoped>
.changes { display: flex; flex-direction: column; gap: var(--space-2); margin-top: var(--space-2); padding-top: 0.625rem; border-top: 2px solid var(--ink); transition: opacity 150ms; }
.changes.stale { opacity: 0.55; }
summary { cursor: pointer; }
h3 { display: inline; margin: 0; font-size: var(--fs-md); }
details > .caption { margin: var(--space-1) 0; }
.data-table { font-size: var(--fs-sm); }
.data-table th, .data-table td { padding-top: 0.4rem; padding-bottom: 0.4rem; }
tbody th { font-weight: 400; white-space: normal; overflow-wrap: anywhere; }
td { white-space: nowrap; }
/* 휴대폰에서 네 칸이 한 화면에 들어오게 칸 여백을 줄인다 */
@media (max-width: 30rem) { .data-table th, .data-table td { padding-left: 0.25rem; padding-right: 0.25rem; } }
.muted-cell { color: var(--text-muted); }
.strong { font-weight: 600; }
.rise { color: var(--rise); }
.fall { color: var(--fall); }
</style>
