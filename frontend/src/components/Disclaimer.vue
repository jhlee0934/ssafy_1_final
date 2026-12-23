<script setup>
import { DISCLAIMER } from '../copy.js'
</script>

<template>
  <p class="disclaimer">{{ DISCLAIMER }}</p>
</template>

<style scoped>
.disclaimer { font-size: var(--fs-sm); color: var(--text-muted); margin: 0; }
</style>
