<script setup>
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { api } from '../api.js'
import { SCREEN_TEXT, FEED_BRIEF_TITLE, FEED_EMPTY, FEED_FALLBACK_NOTE, FEED_LIST_TITLE, FEED_LIST_ORDER, FEED_TOPICS_LABEL, FEED_TYPE_LABEL, FEED_STORIES_TITLE, FEED_AI_TITLE, FEED_AI_EMPTY, LOADING, NEWS_SUMMARY_LOADING, feedQuietText, newsSummaryEmptyText, newsSummarySourceText, summaryItems, feedSummaryLines, storyWhoText, timeText } from '../copy.js'
import { groupByTopic, hasTopic } from '../feed.js'
import { logOpen } from '../events.js'
import MarketBriefing from '../components/MarketBriefing.vue'
import AiSources from '../components/AiSources.vue'
import { useNow } from '../now.js'
import { newsError, shortName } from '../stocks.js'

// 명세서 5.2 /feed: 보유·관심 종목의 뉴스·공시(4.4). 들어올 때 한 번 받고, 탭은 받은 목록을 화면에서만 거른다
const TABS = [{ key: 'all', label: '전체' }, { key: 'news', label: '뉴스' }, { key: 'disclosure', label: '공시' }]
const tab = ref('all')
const feed = ref(null)
const error = ref('')
const now = useNow()

// 피드는 공시도 담아, 503이 아니면 '뉴스를 불러오지 못했습니다' 대신 서버 문장을 쓴다
api('/feed').then((r) => { feed.value = r; loadSummaries(r.summary?.busy ?? []) }, (e) => { error.value = e.status === 503 ? newsError(503) : e.detail })

// 명세서 4.3 news-summary: 기사가 평소보다 많은 내 종목(4.4 busy, 최대 3개)마다 AI 요약 자리를 두고 따로 받는다.
// 목록을 기다리게 하지 않고, 종목 대시보드처럼 요약이 없으면 그 자리에 까닭을 쓴다
const aiSummaries = ref({})
const aiKey = (t) => `${t.market}:${t.symbol}`
function loadSummaries(busy) {
  for (const t of busy) {
    aiSummaries.value = { ...aiSummaries.value, [aiKey(t)]: 'loading' }
    api(`/instruments/${t.market}/${encodeURIComponent(t.symbol)}/news-summary`).then(
      (r) => { aiSummaries.value = { ...aiSummaries.value, [aiKey(t)]: r } },
      () => { aiSummaries.value = { ...aiSummaries.value, [aiKey(t)]: { summary: null, reason: 'unavailable' } } },
    )
  }
}

const shown = computed(() => (feed.value?.results ?? []).filter((r) => tab.value === 'all' || r.type === tab.value))
// 2차 개편: 주제 묶음. 주제 안의 순서는 서버가 준 순서(관련도) 그대로다
const groups = computed(() => groupByTopic(shown.value))
const summaryLines = computed(() => feedSummaryLines(feed.value?.summary))
const stories = computed(() => feed.value?.summary?.stories ?? [])
// 응답에 topic이 하나도 없으면(지금은 늘 그렇다) 0건 주제 목록이 소음이라, 주제 목록 없이 한 목록으로 둔다
const sorted = computed(() => hasTopic(feed.value?.results ?? []))
const sections = computed(() => (sorted.value ? groups.value.filter((g) => g.items.length) : [{ key: 'all', items: shown.value }]))

// 누른 기록이 다음 피드 순서에 쓰인다(4.4). 링크는 새 창으로 바로 열리고 기록은 기다리지 않는다
const open = (r) => logOpen(true, r.type === 'news'
  ? { event: 'open_news', market: r.market, symbol: r.symbol, doc_id: r.doc_id }
  : { event: 'open_disclosure', market: r.market, symbol: r.symbol })
</script>

<template>
  <section class="page">
    <header class="page-head">
      <div>
        <h1>뉴스·공시</h1>
        <p class="caption">{{ SCREEN_TEXT.feedLead }}</p>
      </div>
    </header>

    <!-- 명세서 5.2 /feed: 시장 하루 브리핑을 내 종목 요약보다 먼저. 피드 응답과 따로 받아 피드가 실패해도 보인다 -->
    <MarketBriefing class="market-brief" />

    <p v-if="error" class="form-error">{{ error }}</p>
    <div v-else-if="!feed" aria-busy="true">
      <p class="sr-only" role="status">{{ LOADING }}</p>
      <span v-for="n in 6" :key="n" class="skeleton row-skel"></span>
    </div>
    <template v-else>
      <p v-if="feed.fallback" class="notice">{{ FEED_FALLBACK_NOTE }}</p>
      <!-- 명세서 5.2 /feed: 내 종목 요약(4.4 summary)을 목록보다 먼저 크게. 대체 목록이면 summary가 null이라 칸째 없다 -->
      <section v-if="feed.summary" class="brief" aria-labelledby="brief-title">
        <h2 id="brief-title">{{ FEED_BRIEF_TITLE }}</h2>
        <ul v-if="summaryLines.length" class="summary">
          <li v-for="line in summaryLines" :key="line">{{ line }}</li>
        </ul>
        <div class="ai-box">
          <h3>{{ FEED_AI_TITLE }}</h3>
          <p v-if="!feed.summary.busy.length" class="ai-source">{{ FEED_AI_EMPTY }}</p>
          <div v-for="t in feed.summary.busy" :key="aiKey(t)" class="ai">
            <p class="ai-text">
              <RouterLink :to="`/stocks/${t.market}/${encodeURIComponent(t.symbol)}`">{{ shortName(t.name ?? t.symbol, t.market) }}</RouterLink>
              <span v-if="!aiSummaries[aiKey(t)]?.summary" class="ai-source">{{ aiSummaries[aiKey(t)] === 'loading' || !aiSummaries[aiKey(t)] ? NEWS_SUMMARY_LOADING : newsSummaryEmptyText(aiSummaries[aiKey(t)]) }}</span>
            </p>
            <ul v-if="aiSummaries[aiKey(t)]?.summary" class="ai-items">
              <li v-for="(item, n) in summaryItems(aiSummaries[aiKey(t)].summary)" :key="n">{{ item }}</li>
            </ul>
            <p v-if="aiSummaries[aiKey(t)]?.summary" class="ai-source">{{ newsSummarySourceText(aiSummaries[aiKey(t)]) }}</p>
            <AiSources v-if="aiSummaries[aiKey(t)]?.summary" :sources="aiSummaries[aiKey(t)].sources"
              @open="(s) => open({ type: 'news', market: t.market, symbol: t.symbol, doc_id: s.doc_id })" />
          </div>
        </div>
        <!-- 명세서 4.4 summary.stories: 내 종목 기사를 비슷한 제목끼리 묶은 이야기. 제목은 원문 그대로 -->
        <div v-if="stories.length" class="stories">
          <h3>{{ FEED_STORIES_TITLE }}</h3>
          <ul>
            <li v-for="st in stories" :key="st.doc_id">
              <a :href="st.url" target="_blank" rel="noopener noreferrer" @click="open({ type: 'news', ...st })">{{ st.title }}</a>
              <span class="who">{{ storyWhoText(st) }}</span>
            </li>
          </ul>
        </div>
        <p v-if="!summaryLines.length && !stories.length" class="quiet">{{ feedQuietText(feed.summary.event_days) }}</p>
      </section>

      <section class="originals" aria-labelledby="list-title">
        <div class="list-head">
          <h2 id="list-title">{{ FEED_LIST_TITLE }} <span class="order">{{ FEED_LIST_ORDER }}</span></h2>
          <div class="seg" role="group" aria-label="종류">
            <button v-for="t in TABS" :key="t.key" type="button" :aria-pressed="tab === t.key" @click="tab = t.key">{{ t.label }}</button>
          </div>
        </div>
        <p v-if="!shown.length" class="empty">{{ FEED_EMPTY }}</p>
        <div v-else :class="{ topics: sorted }">
          <nav v-if="sorted" class="index" aria-label="주제">
            <ol>
              <li v-for="g in groups" :key="g.key">
                <a v-if="g.items.length" :href="`#topic-${g.key}`">{{ FEED_TOPICS_LABEL[g.key] }}<span class="n">{{ g.items.length }}</span></a>
                <span v-else class="off">{{ FEED_TOPICS_LABEL[g.key] }}<span class="n">0</span></span>
              </li>
            </ol>
          </nav>
          <div class="sections">
            <section v-for="g in sections" :id="`topic-${g.key}`" :key="g.key" :aria-labelledby="sorted ? `topic-${g.key}-title` : undefined">
              <h3 v-if="sorted" :id="`topic-${g.key}-title`" class="topic-title">{{ FEED_TOPICS_LABEL[g.key] }} <span class="n">{{ g.items.length }}</span></h3>
              <ul class="list">
                <li v-for="r in g.items" :key="`${r.type}:${r.market}:${r.symbol}:${r.doc_id ?? r.url}`">
                  <div class="meta">
                    <span class="chip">{{ FEED_TYPE_LABEL[r.type] ?? r.type }}</span>
                    <RouterLink :to="`/stocks/${r.market}/${r.symbol}`" class="stock">{{ shortName(r.name, r.market) ?? r.symbol }}</RouterLink>
                    <time :datetime="r.published_at">{{ timeText(r.published_at, { now, dateOnly: r.type === 'disclosure' }) }}</time>
                  </div>
                  <a v-if="r.url" :href="r.url" target="_blank" rel="noopener noreferrer" class="title" @click="open(r)">{{ r.title }}</a>
                  <!-- 원문 문서가 없는 미국 공시는 url이 null이다(silver primary_doc). 열리지 않는 링크와 열람 기록 대신 종목 화면으로 보낸다 -->
                  <RouterLink v-else :to="`/stocks/${r.market}/${r.symbol}`" class="title">{{ r.title }}</RouterLink>
                  <p v-if="r.type === 'news' && r.description" class="desc">{{ r.description }}</p>
                </li>
              </ul>
            </section>
          </div>
        </div>
      </section>
    </template>
  </section>
</template>

<style scoped>
.topics { display: grid; grid-template-columns: minmax(10rem, 13rem) minmax(0, 48rem); gap: var(--space-4); align-items: start; }
.index { position: sticky; top: var(--space-4); display: flex; flex-direction: column; gap: var(--space-2); }
.index ol { list-style: none; margin: 0; padding: 0; border-top: 2px solid var(--ink); }
.index li { border-bottom: 1px solid var(--border); }
.index a, .index .off { display: flex; justify-content: space-between; padding: 0.55rem 0; color: var(--text); font-weight: 600; }
.index a:hover { color: var(--accent); }
.index .off { color: var(--text-muted); font-weight: 400; }
.n { color: var(--text-muted); font-weight: 400; font-variant-numeric: tabular-nums; }
.sections { display: flex; flex-direction: column; gap: var(--space-4); min-width: 0; }
.sections section { scroll-margin-top: var(--space-4); }
.topic-title { margin: 0 0 var(--space-2); font-size: var(--fs-md); }
.sections, .list { max-width: 48rem; }
/* 휴대폰은 주제 목록을 위에 한 줄로 */
@media (max-width: 48rem) {
  .topics { grid-template-columns: minmax(0, 1fr); }
  .index { position: static; }
  .index ol { display: flex; flex-wrap: wrap; gap: 0 var(--space-3); border-top: 0; }
  .index li { border-bottom: 0; }
  .index a, .index .off { gap: 0.375rem; min-height: 44px; align-items: center; padding: 0; }
}
.list { list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--border); }
.list li { display: flex; flex-direction: column; gap: var(--space-1); padding: 0.75rem 0; border-bottom: 1px solid var(--border); }
.meta { display: flex; align-items: center; gap: var(--space-2); font-size: var(--fs-sm); color: var(--text-muted); }
.row-skel { height: 4rem; margin-top: 2px; }
.stock { font-weight: 600; color: var(--text); }
.meta time { margin-left: auto; font-variant-numeric: tabular-nums; white-space: nowrap; }
.title { font-weight: 600; color: var(--text); text-wrap: pretty; overflow-wrap: anywhere; }
.title:hover { color: var(--accent); }
.desc { margin: 0; font-size: var(--fs-sm); color: var(--text-muted); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.market-brief { max-width: 48rem; margin: 0 0 var(--space-3); }
.brief { display: grid; gap: var(--space-3); max-width: 48rem; margin: 0 0 var(--space-4); padding: var(--space-3) 0; border-top: 2px solid var(--ink); border-bottom: 1px solid var(--border); }
.brief h2 { margin: 0; font-size: var(--fs-md); }
.quiet { margin: 0; color: var(--text-muted); }
.ai-box h3 { margin: 0 0 var(--space-1); font-size: var(--fs-sm); font-weight: 600; color: var(--text-muted); }
.ai + .ai { margin-top: var(--space-2); }
.ai-text { margin: 0; line-height: 1.6; text-wrap: pretty; }
.ai-text a { font-weight: 600; margin-right: 0.25rem; }
.ai-items { margin: var(--space-1) 0 0; padding-left: 1.1rem; line-height: 1.6; }
.ai-items li { text-wrap: pretty; }
.ai-source { margin: var(--space-1) 0 0; font-size: var(--fs-sm); color: var(--text-muted); }
.stories h3 { margin: 0 0 var(--space-1); font-size: var(--fs-sm); font-weight: 600; color: var(--text-muted); }
.stories ul { margin: 0; padding-left: 1.1rem; font-size: var(--fs-sm); }
.stories li { padding: 0.125rem 0; }
.stories a { color: var(--text); overflow-wrap: anywhere; }
.stories a:hover { color: var(--accent); }
.who { margin-left: 0.375rem; color: var(--text-muted); white-space: nowrap; }
.summary { margin: 0; padding: 0; list-style: none; display: grid; gap: var(--space-2); font-weight: 600; text-wrap: pretty; }
/* 요약보다 무게를 낮춘 보조 칸. 종류 탭은 이 목록만 거르므로 목록 제목 옆에 둔다 */
.list-head { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--space-2); max-width: 48rem; margin-bottom: var(--space-2); }
.list-head h2 { margin: 0; font-size: var(--fs-sm); font-weight: 600; color: var(--text-muted); }
.order { margin-left: 0.375rem; font-weight: 400; }
</style>
