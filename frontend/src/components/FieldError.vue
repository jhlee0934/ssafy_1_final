<script setup>
import { computed } from 'vue'

const props = defineProps({ error: { type: Object, default: null }, name: { type: String, required: true } })
const message = computed(() => props.error?.fields?.[props.name]?.[0] ?? null)
</script>

<template>
  <p v-if="message" class="field-error" role="alert">{{ message }}</p>
</template>

<style scoped>
.field-error { margin: var(--space-1) 0 0; font-size: var(--fs-sm); color: var(--danger); }
</style>
