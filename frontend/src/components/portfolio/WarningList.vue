<script setup>
import { computed } from 'vue'
import { trendDownText, warningText } from '../../copy.js'

// 명세서 5.3의 경고와 보유 종목 하락 전환(설계 6.6). 둘 다 없으면 아무것도 그리지 않는다
const props = defineProps({ result: { type: Object, required: true }, profileName: { type: String, required: true } })
const trendDown = computed(() => props.result.assets.filter((a) => a.trend_down))
</script>

<template>
  <section v-if="result.warnings.length || trendDown.length" class="card warn warnings" aria-label="경고">
    <ul v-if="result.warnings.length">
      <li v-for="(w, n) in result.warnings" :key="n">{{ warningText(w, result, profileName) }}</li>
    </ul>
    <div v-if="trendDown.length" class="trend">
      <h3>보유 종목 하락 전환</h3>
      <ul>
        <li v-for="a in trendDown" :key="`${a.market}:${a.symbol}`">{{ trendDownText(a) }}</li>
      </ul>
    </div>
  </section>
</template>

<style scoped>
.warnings { padding: 0.75rem 1.25rem; display: flex; flex-direction: column; gap: var(--space-2); }
ul { margin: 0; padding-left: 1.1rem; display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--fs-md); }
h3 { margin: 0 0 var(--space-1); font-size: var(--fs-sm); }
</style>
