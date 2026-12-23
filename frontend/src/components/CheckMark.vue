<script setup>
import { ref } from 'vue'
import { checkLabel } from '../copy.js'
import Icon from './Icon.vue'

// 점검 항목 느낌표(사용자 피드백 2026-12-21). 마우스를 올리면 보이고, 누르면 고정된다(휴대폰은 누르기만 된다).
// 트리맵 칸 위 느낌표는 SVG라 HoldingsTreemap이 같은 모양(.check-pop)을 따로 그린다
defineProps({ items: { type: Array, required: true } })
const hover = ref(false)
const pinned = ref(false)
</script>

<template>
  <span v-if="items.length" class="check" @mouseenter="hover = true" @mouseleave="hover = false" @keydown.esc="pinned = false">
    <button type="button" class="check-mark" :aria-label="checkLabel(items.length)" :aria-expanded="hover || pinned" @click="pinned = !pinned">
      <Icon name="alert" :size="16" />
    </button>
    <ul v-show="hover || pinned" class="check-pop" role="list">
      <li v-for="t in items" :key="t">{{ t }}</li>
    </ul>
  </span>
</template>

<style scoped>
.check { position: relative; display: inline-flex; vertical-align: middle; }
.check-pop { position: absolute; top: calc(100% + 0.25rem); right: 0; }
</style>
