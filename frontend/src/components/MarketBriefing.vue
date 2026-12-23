<script setup>
import { ref } from 'vue'
import { api } from '../api.js'
import { BRIEFING_TITLE, MARKET_NAMES, NEWS_SUMMARY_LOADING, briefingEmptyText, summaryItems, briefingSourceText } from '../copy.js'
import AiLines from './AiLines.vue'
import AiNote from './AiNote.vue'
import AiSources from './AiSources.vue'

// 명세서 5.2 첫 화면·/feed: 시장 하루 브리핑(4.3 news-briefing). 국내·미국을 따로 받아 하나가 늦거나 실패해도 다른 쪽은 보인다.
// 칸은 늘 두고 요약이 없으면 까닭을 쓴다(종목 요약과 같은 규칙)
const MARKETS = ['kr', 'us']
const briefs = ref(Object.fromEntries(MARKETS.map((m) => [m, 'loading'])))
for (const m of MARKETS) {
  api(`/news/briefing?market=${m}`).then(
    (r) => { briefs.value = { ...briefs.value, [m]: r } },
    () => { briefs.value = { ...briefs.value, [m]: { summary: null, reason: 'unavailable' } } },
  )
}
const stateOf = (b) => {
  if (b === 'loading') return { loading: NEWS_SUMMARY_LOADING }
  return b.summary ? { lines: summaryItems(b.summary), source: briefingSourceText(b) } : { empty: briefingEmptyText(b) }
}
</script>

<template>
  <AiNote :title="BRIEFING_TITLE">
    <div class="cols">
      <article v-for="m in MARKETS" :key="m" class="col">
        <h3>{{ MARKET_NAMES[m] }}</h3>
        <AiLines v-bind="stateOf(briefs[m])"><AiSources :sources="briefs[m].sources" /></AiLines>
      </article>
    </div>
  </AiNote>
</template>

<style scoped>
.cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(18rem, 100%), 1fr)); gap: var(--space-3); }
.col { min-width: 0; }
.col h3 { color: var(--text-muted); }
</style>
