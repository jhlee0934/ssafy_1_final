<script setup>
import { ref } from 'vue'
import { api } from '../api.js'
import { BRIEFING_TITLE, MARKET_NAMES, NEWS_SUMMARY_LOADING, briefingEmptyText, summaryItems, briefingSourceText } from '../copy.js'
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
</script>

<template>
  <section class="briefing" aria-labelledby="briefing-title">
    <h2 id="briefing-title">{{ BRIEFING_TITLE }}</h2>
    <div class="cols">
      <article v-for="m in MARKETS" :key="m" class="col" :aria-busy="briefs[m] === 'loading'">
        <h3>{{ MARKET_NAMES[m] }}</h3>
        <p v-if="briefs[m] === 'loading'" class="muted">{{ NEWS_SUMMARY_LOADING }}</p>
        <template v-else-if="briefs[m].summary">
          <ul class="items">
            <li v-for="(item, n) in summaryItems(briefs[m].summary)" :key="n">{{ item }}</li>
          </ul>
          <p class="muted">{{ briefingSourceText(briefs[m]) }}</p>
          <AiSources :sources="briefs[m].sources" />
        </template>
        <p v-else class="muted">{{ briefingEmptyText(briefs[m]) }}</p>
      </article>
    </div>
  </section>
</template>

<style scoped>
.briefing { display: grid; gap: var(--space-2); padding: var(--space-3) 0; border-top: 2px solid var(--ink); border-bottom: 1px solid var(--border); }
.briefing h2 { margin: 0; font-size: var(--fs-md); }
.cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(18rem, 1fr)); gap: var(--space-3); }
.col h3 { margin: 0 0 var(--space-1); font-size: var(--fs-sm); font-weight: 600; color: var(--text-muted); }
.items { margin: 0; padding-left: 1.1rem; line-height: 1.6; }
.items li { text-wrap: pretty; }
.items li + li { margin-top: 0.125rem; }
.muted { margin: var(--space-1) 0 0; font-size: var(--fs-sm); color: var(--text-muted); }
</style>
