<script setup>
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { api } from '../api.js'
import { FEED_EMPTY, FEED_FALLBACK_NOTE, FEED_TYPE_LABEL, timeText } from '../copy.js'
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
        <p class="muted">보유·관심 종목과 최근에 열어 본 종목의 소식을 모았습니다.</p>
      </div>
      <div class="seg" role="group" aria-label="종류">
        <button v-for="t in TABS" :key="t.key" type="button" :aria-pressed="tab === t.key" @click="tab = t.key">{{ t.label }}</button>
      </div>
    </header>

    <p v-if="error" class="form-error">{{ error }}</p>
    <p v-else-if="!feed" class="muted">불러오는 중…</p>
    <template v-else>
      <p v-if="feed.fallback" class="note">{{ FEED_FALLBACK_NOTE }}</p>
      <p v-if="!shown.length" class="muted">{{ FEED_EMPTY }}</p>
      <ul v-else class="card list">
        <li v-for="r in shown" :key="`${r.type}:${r.market}:${r.symbol}:${r.doc_id ?? r.url}`">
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
    </template>
  </section>
</template>

<style scoped>
.note { margin: 0; padding: 0.6rem 0.75rem; border-radius: var(--radius-sm); background: var(--warn-bg); border: 1px solid var(--warn-border); font-size: var(--fs-sm); }
.list { list-style: none; margin: 0; padding: 0; }
.list li { display: flex; flex-direction: column; gap: var(--space-1); padding: 0.85rem 1.25rem; }
.list li + li { border-top: 1px solid var(--border); }
.meta { display: flex; align-items: center; gap: var(--space-2); font-size: var(--fs-xs); color: var(--text-muted); }
.stock { font-weight: 600; color: var(--text); }
.meta time { margin-left: auto; font-variant-numeric: tabular-nums; white-space: nowrap; }
.title { font-weight: 600; color: var(--text); text-wrap: pretty; }
.title:hover { color: var(--accent); }
.desc { margin: 0; font-size: var(--fs-sm); color: var(--text-muted); line-height: 1.5; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
</style>
