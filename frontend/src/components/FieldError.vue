<script setup>
import { computed } from 'vue'

const props = defineProps({ error: { type: Object, default: null }, name: { type: String, required: true } })
const message = computed(() => props.error?.fields?.[props.name]?.[0] ?? null)
</script>

<template>
  <p v-if="message" class="field-error" role="alert">{{ message }}</p>
</template>

<style scoped>
.field-error { margin: 0.25rem 0 0; font-size: 0.8rem; color: var(--grade-5); }
</style>
