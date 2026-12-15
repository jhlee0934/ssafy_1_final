<script setup>
import { ref } from 'vue'
import { api } from '../api.js'
import { MARKET_NAMES, marketSentimentText, nextCheckText } from '../copy.js'
import Term from './Term.vue'

// 종목 목록 위와 주 화면에 두는 시장 심리 한 줄(명세서 5.2·5.3). 로그인 없이 받는 시장 정보라 컴포넌트가 직접 부른다.
// 두 시장 다 없으면 서버가 503을 주므로 칸째 숨기고, 한 시장만 없으면 그 시장을 '아직 없음'으로 둔다
const data = ref(null)
api('/market/sentiment').then((r) => { data.value = r }, () => {})
</script>

<template>
  <p v-if="data" class="sentiment">
    <span class="title"><Term k="market_sentiment">시장 심리</Term></span>
    <span v-for="m in ['kr', 'us']" :key="m" class="market">
      {{ MARKET_NAMES[m] }} <strong>{{ marketSentimentText(data[m]) }}</strong>
      <span v-if="data[m]?.zone" class="date">{{ nextCheckText(data[m].date) }} 기준</span>
    </span>
    <span class="scale">0 공포 ~ 100 탐욕</span>
  </p>
</template>

<style scoped>
.sentiment { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--space-1) var(--space-4); margin: 0; font-size: var(--fs-sm); }
.title { font-weight: 600; color: var(--text-muted); }
.market strong { font-weight: 600; }
.date, .scale { color: var(--text-muted); }
.date { margin-left: var(--space-1); }
</style>
