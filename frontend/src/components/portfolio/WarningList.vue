<script setup>
import { computed } from 'vue'
import { trendDownText, warningText } from '../../copy.js'

// 명세서 5.3의 경고와 보유 종목 하락 전환(설계 6.6)을 번호 붙인 '점검 항목' 한 목록으로. 둘 다 없으면 그리지 않는다
const props = defineProps({ result: { type: Object, required: true }, profileName: { type: String, required: true } })
const items = computed(() => [
  ...props.result.warnings.map((w) => warningText(w, props.result, props.profileName)),
  ...props.result.assets.filter((a) => a.trend_down).map(trendDownText),
])
</script>

<template>
  <section v-if="items.length" class="warnings" aria-labelledby="warnings-title">
    <div>
      <h2 id="warnings-title">점검 항목 <span class="n">{{ items.length }}</span></h2>
      <p class="caption">기준을 벗어난 값과 하락 전환</p>
    </div>
    <ol>
      <li v-for="(t, i) in items" :key="t"><span class="i">{{ String(i + 1).padStart(2, '0') }}</span><span>{{ t }}</span></li>
    </ol>
  </section>
</template>

<style scoped>
.warnings { display: grid; grid-template-columns: 12.5rem minmax(0, 1fr); gap: var(--space-2) 3.5rem; padding: 1.75rem 0; border-bottom: 1px solid var(--border); }
h2 { margin: 0; }
.n { color: var(--danger); font-variant-numeric: tabular-nums; }
ol { margin: 0; padding: 0; list-style: none; border-top: 1px solid var(--text); }
li { display: grid; grid-template-columns: 1.75rem minmax(0, 1fr); padding: 0.5625rem 0; border-bottom: 1px solid var(--border); text-wrap: pretty; word-break: keep-all; }
.i { color: var(--text-muted); font-variant-numeric: tabular-nums; font-size: var(--fs-sm); padding-top: 0.125rem; }
@media (max-width: 48rem) { .warnings { grid-template-columns: minmax(0, 1fr); } }
</style>
