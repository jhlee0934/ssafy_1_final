<script setup>
import { computed, ref } from 'vue'
import { flagBox, flagUrl, logoUrl } from '../logo.js'

// 종목 로고. 이름이 바로 옆에 있어 장식으로만 둔다(화면 낭독기에는 읽히지 않는다)
// collapse: 로고가 없으면 자리도 없앤다. 여러 줄을 맞춰야 하는 목록·표에서는 쓰지 않는다
const props = defineProps({
  market: { type: String, required: true }, symbol: { type: String, required: true },
  size: { type: Number, default: 28 }, collapse: Boolean,
})

const url = computed(() => logoUrl(props.market, props.symbol))
// 로고가 없는 종목은 받아 보고서야 안다. 국기만 남지 않게 로고가 그려진 뒤에 겹친다
const loaded = ref(null)
const failed = ref(null)
const rem = (px) => `${px / 16}rem`
const flagStyle = computed(() => {
  const f = flagBox(props.size)
  return { left: rem(f.x), top: rem(f.y), width: rem(f.w), height: rem(f.h) }
})
</script>

<template>
  <!-- 로고가 없으면(404) alt가 빈 img는 아무것도 그리지 않는다. 자리는 바깥 칸이 지켜 이름 줄이 맞는다 -->
  <span v-if="!collapse || failed !== url" class="logo" :style="{ width: rem(size), height: rem(size) }" aria-hidden="true">
    <span class="pic"><img :src="url" alt="" loading="lazy" decoding="async" @load="loaded = url" @error="failed = url"></span>
    <img v-if="loaded === url" class="flag" :src="flagUrl(market)" :style="flagStyle" alt="">
  </span>
</template>

<style scoped>
.logo { position: relative; display: block; flex: none; }
.pic { display: block; width: 100%; height: 100%; overflow: hidden; }
.flag { position: absolute; }
.pic img { display: block; max-width: 100%; max-height: 100%; }
</style>
