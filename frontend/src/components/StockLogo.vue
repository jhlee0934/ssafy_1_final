<script setup>
import { logoUrl } from '../logo.js'

// 종목 로고. 이름이 바로 옆에 있어 장식으로만 둔다(화면 낭독기에는 읽히지 않는다)
defineProps({ market: { type: String, required: true }, symbol: { type: String, required: true } })
</script>

<template>
  <!-- 로고가 없으면(404) alt가 빈 img는 아무것도 그리지 않는다. 자리는 바깥 칸이 지켜 이름 줄이 맞는다 -->
  <span class="logo" aria-hidden="true"><img :src="logoUrl(market, symbol)" alt="" loading="lazy" decoding="async"></span>
</template>

<style scoped>
.logo { display: block; flex: none; width: 1.75rem; height: 1.75rem; overflow: hidden; }
.logo img { display: block; max-width: 100%; max-height: 100%; }
</style>
