<script setup>
import { computed } from 'vue'
import { CYCLICAL_NOTE, NOT_COMPUTED, PER_NOT_COMPUTED_NOTE, opIncomeText } from '../../copy.js'
import { CYCLICAL_SECTORS } from '../../stocks.js'
import Term from '../Term.vue'

const props = defineProps({
  fundamentals: { type: Object, default: null },
  sector: { type: String, default: null },
})

// 백분위(0~100)는 낮을수록 같은 무리 안에서 값이 작다는 뜻일 뿐 판정이 아니다(명세서 5.5)
const METRICS = [
  { key: 'per', term: 'per', positions: [['per_sector_pct', '업종 안'], ['per_5y_pct', '최근 5년 안']] },
  { key: 'pbr', term: 'pbr', positions: [['pbr_sector_pct', '업종 안'], ['pbr_5y_pct', '최근 5년 안']] },
]
const f = computed(() => props.fundamentals)
const cyclical = computed(() => CYCLICAL_SECTORS.has(props.sector))
const missing = computed(() => METRICS.some((m) => f.value?.[m.key] === null || f.value?.[m.key] === undefined))
</script>

<template>
  <section class="card" aria-labelledby="level-title">
    <h2 id="level-title">가격 수준</h2>
    <div v-for="m in METRICS" :key="m.key" class="metric">
      <p class="metric-head"><Term :k="m.term" /> <strong>{{ f?.[m.key] != null ? f[m.key].toFixed(1) : NOT_COMPUTED }}</strong></p>
      <template v-if="f?.[m.key] != null">
        <div v-for="[pk, label] in m.positions" :key="pk" class="pos">
          <span class="pos-label">{{ label }}</span>
          <span class="track" aria-hidden="true">
            <span v-if="f[pk] != null" class="marker" :style="{ left: `${f[pk]}%` }" />
          </span>
          <span class="pos-value">{{ f[pk] != null ? `${Math.round(f[pk])}` : '없음' }}</span>
        </div>
      </template>
    </div>
    <p class="note muted">
      <Term k="per_position" />는 0(가장 낮음)~100(가장 높음)입니다.
      <template v-if="missing"> {{ PER_NOT_COMPUTED_NOTE }}</template>
    </p>
    <p v-if="cyclical" class="note muted">{{ CYCLICAL_NOTE }}</p>

    <h2 class="sub">업황·실적</h2>
    <p class="metric-head">{{ f?.op_income_yoy != null ? opIncomeText(f.op_income_yoy) : `영업이익 증가율 ${NOT_COMPUTED}` }}</p>
    <p class="note muted">업종 지표는 준비 중입니다.</p>
    <p v-if="f?.as_of" class="as-of">기준일 {{ f.as_of }}</p>
  </section>
</template>

<style scoped>
.metric { margin-bottom: 0.75rem; }
.metric-head { margin: 0 0 0.35rem; display: flex; gap: 0.5rem; align-items: baseline; }
.metric-head strong { font-variant-numeric: tabular-nums; }
.pos { display: grid; grid-template-columns: 5.5rem 1fr 2rem; align-items: center; gap: 0.5rem; font-size: 0.8rem; margin-bottom: 0.25rem; }
.pos-label { color: var(--text-muted); }
.track { position: relative; height: 0.4rem; border-radius: 999px; background: var(--background); border: 1px solid var(--border); }
.marker { position: absolute; top: 50%; width: 0.75rem; height: 0.75rem; border-radius: 50%; background: var(--accent); transform: translate(-50%, -50%); border: 2px solid var(--surface); }
.pos-value { text-align: right; font-variant-numeric: tabular-nums; color: var(--text-muted); }
.note { font-size: 0.8rem; margin: 0.4rem 0 0; line-height: 1.5; }
.sub { margin-top: 1.25rem; }
</style>
