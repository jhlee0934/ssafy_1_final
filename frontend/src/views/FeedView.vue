<script setup>
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { api } from '../api.js'
import { SCREEN_TEXT, FEED_EMPTY, FEED_FALLBACK_NOTE, FEED_TOPIC_NOTE, FEED_TOPICS_LABEL, FEED_TYPE_LABEL, FEED_STORIES_TITLE, LOADING, feedSummaryLines, storyWhoText, timeText } from '../copy.js'
import { UNSORTED, groupByTopic } from '../feed.js'
import { logOpen } from '../events.js'
import { useNow } from '../now.js'
import { newsError, shortName } from '../stocks.js'

// 명세서 5.2 /feed: 보유·관심 종목의 뉴스·공시(4.4). 들어올 때 한 번 받고, 탭은 받은 목록을 화면에서만 거른다
const TABS = [{ key: 'all', label: '전체' }, { key: 'news', label: '뉴스' }, { key: 'disclosure', label: '공시' }]
const tab = ref('all')
const feed = ref(null)
const error = ref('')
const now = useNow()

// 피드는 공시도 담아, 503이 아니면 '뉴스를 불러오지 못했습니다' 대신 서버 문장을 쓴다
api('/feed').then((r) => { feed.value = r }, (e) => { error.value = e.status === 503 ? newsError(503) : e.detail })

const shown = computed(() => (feed.value?.results ?? []).filter((r) => tab.value === 'all' || r.type === tab.value))
// 2차 개편: 주제 묶음. 주제 안의 순서는 서버가 준 순서(관련도) 그대로다
const groups = computed(() => groupByTopic(shown.value))
const summaryLines = computed(() => feedSummaryLines(feed.value?.summary))
const allUnsorted = computed(() => shown.value.length > 0 && groups.value.every((g) => g.key === UNSORTED || !g.items.length))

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
      <div class="seg" role="group" aria-label="종류">
        <button v-for="t in TABS" :key="t.key" type="button" :aria-pressed="tab === t.key" @click="tab = t.key">{{ t.label }}</button>
      </div>
    </header>

    <p v-if="error" class="form-error">{{ error }}</p>
    <div v-else-if="!feed" aria-busy="true">
      <p class="sr-only" role="status">{{ LOADING }}</p>
      <span v-for="n in 6" :key="n" class="skeleton row-skel"></span>
    </div>
    <template v-else>
      <p v-if="feed.fallback" class="notice">{{ FEED_FALLBACK_NOTE }}</p>
      <!-- 명세서 4.4 summary: 내 종목 중 기사가 몰린 종목·주의 공시를 목록 위에 먼저 -->
      <ul v-if="summaryLines.length" class="summary">
        <li v-for="line in summaryLines" :key="line">{{ line }}</li>
      </ul>
      <!-- 명세서 4.4 summary.stories: 내 종목 기사를 비슷한 제목끼리 묶은 이야기. 제목은 원문 그대로 -->
      <div v-if="feed.summary?.stories?.length" class="stories">
        <h2>{{ FEED_STORIES_TITLE }}</h2>
        <ul>
          <li v-for="st in feed.summary.stories" :key="st.doc_id">
            <a :href="st.url" target="_blank" rel="noopener noreferrer" @click="open({ type: 'news', ...st })">{{ st.title }}</a>
            <span class="who">{{ storyWhoText(st) }}</span>
          </li>
        </ul>
      </div>
      <p v-if="!shown.length" class="empty">{{ FEED_EMPTY }}</p>
      <div v-else class="topics">
        <nav class="index" aria-label="주제">
          <ol>
            <li v-for="g in groups" :key="g.key">
              <a v-if="g.items.length" :href="`#topic-${g.key}`">{{ FEED_TOPICS_LABEL[g.key] }}<span class="n">{{ g.items.length }}</span></a>
              <span v-else class="off">{{ FEED_TOPICS_LABEL[g.key] }}<span class="n">0</span></span>
            </li>
          </ol>
          <p v-if="allUnsorted" class="caption">{{ FEED_TOPIC_NOTE }}</p>
        </nav>
        <div class="sections">
          <section v-for="g in groups.filter((x) => x.items.length)" :id="`topic-${g.key}`" :key="g.key" :aria-labelledby="`topic-${g.key}-title`">
            <h2 :id="`topic-${g.key}-title`" class="topic-title">{{ FEED_TOPICS_LABEL[g.key] }} <span class="n">{{ g.items.length }}</span></h2>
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
.stories { margin: 0 0 var(--space-3); font-size: var(--fs-sm); }
.stories h2 { margin: 0 0 var(--space-1); font-size: var(--fs-sm); font-weight: 600; color: var(--text-muted); }
.stories ul { margin: 0; padding-left: 1.1rem; }
.stories li { padding: 0.125rem 0; }
.stories a { color: var(--text); overflow-wrap: anywhere; }
.stories a:hover { color: var(--accent); }
.who { margin-left: 0.375rem; color: var(--text-muted); white-space: nowrap; }
.summary { margin: 0 0 var(--space-3); padding: var(--space-2) var(--space-3); list-style: none; border: 1px solid var(--border); font-size: var(--fs-sm); display: grid; gap: var(--space-1); }
</style>
