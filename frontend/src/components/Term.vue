<script setup>
import { computed, ref, useId } from 'vue'
import { GLOSSARY } from '../glossary.js'

const props = defineProps({ k: { type: String, required: true } })
const entry = computed(() => GLOSSARY[props.k])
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
  padding: 0.5rem 0.75rem; border-radius: 6px; background: var(--text); color: #fff;
  font-size: 0.8rem; line-height: 1.5; font-weight: 400; text-decoration: none;
}
</style>
