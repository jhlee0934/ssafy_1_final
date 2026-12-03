<script setup>
import { warningText } from '../../copy.js'

// 명세서 5.3의 경고. 경고가 없으면 아무것도 그리지 않는다
defineProps({ result: { type: Object, required: true }, profileName: { type: String, required: true } })
</script>

<template>
  <section v-if="result.warnings.length" class="warnings" aria-label="경고">
    <ul>
      <li v-for="(w, n) in result.warnings" :key="n">{{ warningText(w, result, profileName) }}</li>
    </ul>
  </section>
</template>

<style scoped>
.warnings { background: #fff7ed; border: 1px solid #fed7aa; border-radius: 10px; padding: 0.75rem 1.25rem; }
ul { margin: 0; padding-left: 1.1rem; display: flex; flex-direction: column; gap: 0.3rem; font-size: 0.9rem; }
</style>
