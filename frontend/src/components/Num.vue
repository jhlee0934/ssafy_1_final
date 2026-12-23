<script setup>
import { computed } from 'vue'
import { splitUnit } from '../copy.js'

// 숫자 뒤 단위(원, %, 주)를 작게 흐리게 쓴다(명세서 5.5)
const props = defineProps({ text: { type: String, required: true } })
const parts = computed(() => splitUnit(props.text))
</script>

<template><span class="num-v">{{ parts.num }}</span><span v-if="parts.unit" class="unit">{{ parts.unit }}</span></template>
