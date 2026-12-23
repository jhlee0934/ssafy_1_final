<script setup>
import { computed, ref, useId } from 'vue'
import { GLOSSARY } from '../glossary.js'

// text: 용어집에 없는 이 화면만의 풀이(예: 자산 배분 기준의 출처)를 같은 툴팁으로 보인다
const props = defineProps({ k: { type: String, default: '' }, text: { type: String, default: '' } })
const entry = computed(() => (props.text ? { desc: props.text } : GLOSSARY[props.k]))
const open = ref(false)
const id = useId()
</script>

<template>
  <span v-if="entry" class="term" tabindex="0" :aria-describedby="id"
    @mouseenter="open = true" @mouseleave="open = false" @focus="open = true" @blur="open = false"
    @keydown.esc="open = false">
    <slot>{{ entry.term }}</slot>
    <span v-show="open" :id="id" role="tooltip" class="tip">{{ entry.desc }}</span>
  </span>
  <span v-else><slot /></span>
</template>

<style scoped>
.term { position: relative; text-decoration: underline dotted; text-underline-offset: 3px; cursor: help; }
.tip {
  position: absolute; left: 0; top: calc(100% + 6px); z-index: 10; width: 18rem;
  padding: 0.6rem 0.8rem; border: 1px solid var(--border-control); border-radius: var(--radius-md); background: var(--background); color: var(--text);
  box-shadow: var(--shadow-pop); font-size: var(--fs-sm); line-height: 1.5; font-weight: 400; text-decoration: none; transform-origin: top left; animation: var(--a-pop);
}
</style>
