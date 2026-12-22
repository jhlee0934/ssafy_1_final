<script setup>
import { computed, ref, watch } from 'vue'
import { api } from '../../api.js'
import { logOpen } from '../../events.js'
import { latest } from '../../portfolio.js'
import { SCREEN_TEXT, LOADING, NEWS_SUMMARY_LOADING, STORIES_TITLE, digestAsOfText, newsSummaryEmptyText, newsSummarySourceText, summaryItems, kstDate, newsDigestText, storyCountText } from '../../copy.js'
import { newsError } from '../../stocks.js'
import { useAuthStore } from '../../stores/auth.js'
import AiSources from '../AiSources.vue'

// 명세서 5.4 뉴스. 대시보드 본문과 따로 받아 뉴스 검색 서버가 꺼져도 다른 카드를 막지 않는다
const props = defineProps({
  market: { type: String, required: true },
  symbol: { type: String, required: true },
  // 명세서 4.3 digest 응답(종목 상세가 받는다). 없거나 늦으면 요약 줄만 빠진다
  digest: { type: Object, default: null },
  // 명세서 4.3 news-summary(종목 상세가 받는다). 'loading' | 응답 | null(로그인 정보가 오기 전, 칸이 없다)
  newsSummary: { type: [Object, String], default: null },
})
const auth = useAuthStore()
const items = ref(null)
const error = ref(null)
const turn = latest()
// 명세서 5.4: 요약 문장을 먼저 두고 목록은 최근 3건만, 나머지는 펼쳐 본다
const FIRST = 3
const all = ref(false)
const shown = computed(() => (all.value ? items.value : items.value?.slice(0, FIRST)))
const summary = computed(() => newsDigestText(props.digest?.news, props.digest?.as_of))
const stories = computed(() => props.digest?.news?.stories ?? [])

async function load() {
  const token = turn.next()
  items.value = error.value = null
  all.value = false
  try {
    const rows = await api(`/instruments/${props.market}/${encodeURIComponent(props.symbol)}/news`)
    if (turn.isLatest(token)) items.value = rows
  } catch (e) {
    if (turn.isLatest(token)) error.value = newsError(e.status)
  }
}
watch(() => [props.market, props.symbol], load, { immediate: true })

const open = (n) => logOpen(!!auth.user, { event: 'open_news', market: props.market, symbol: props.symbol, doc_id: n.doc_id })
</script>

<template>
  <div class="section">
    <p v-if="newsSummary === 'loading'" class="ai-loading" role="status">{{ NEWS_SUMMARY_LOADING }}</p>
    <div v-else-if="newsSummary?.summary" class="ai">
      <ul class="ai-text">
        <li v-for="(item, n) in summaryItems(newsSummary.summary)" :key="n">{{ item }}</li>
      </ul>
      <p class="ai-source">{{ newsSummarySourceText(newsSummary) }}</p>
      <AiSources :sources="newsSummary.sources" @open="open" />
    </div>
    <p v-else-if="newsSummary" class="ai-loading">AI 요약: {{ newsSummaryEmptyText(newsSummary) }}</p>
    <p v-if="summary" class="digest">{{ summary }} <span class="asof">{{ digestAsOfText(digest.as_of) }}</span></p>
    <div v-if="stories.length" class="stories">
      <h3>{{ STORIES_TITLE }}</h3>
      <ul>
        <li v-for="st in stories" :key="st.doc_id">
          <a :href="st.url" target="_blank" rel="noopener noreferrer" @click="open(st)">{{ st.title }}</a>
          <span class="count">{{ storyCountText(st.count) }}</span>
        </li>
      </ul>
    </div>
    <p v-if="error" class="empty">{{ error }}</p>
    <span v-else-if="!items" class="skeleton" style="height: 6rem" role="status" :aria-label="LOADING"></span>
    <p v-else-if="!items.length" class="empty">{{ SCREEN_TEXT.newsEmpty }}</p>
    <ul v-else class="news">
      <li v-for="n in shown" :key="n.doc_id">
        <span class="date">{{ kstDate(n.published_at) }}</span>
        <div class="body">
          <a :href="n.url" target="_blank" rel="noopener noreferrer" @click="open(n)">{{ n.title }}</a>
          <p v-if="n.description" class="desc">{{ n.description }}</p>
        </div>
      </li>
    </ul>
    <button v-if="items?.length > FIRST && !all" type="button" class="more link" @click="all = true">뉴스 {{ items.length }}건 모두 보기</button>
  </div>
</template>

<style scoped>
.ai { margin: 0 0 var(--space-3); }
.ai-text { margin: 0; padding-left: 1.1rem; line-height: 1.6; }
.ai-source, .ai-loading { margin: var(--space-1) 0 0; font-size: var(--fs-sm); color: var(--text-muted); }
.ai-loading { margin: 0 0 var(--space-2); }
.digest { margin: 0 0 var(--space-2); font-size: var(--fs-sm); }
.asof { color: var(--text-muted); white-space: nowrap; }
.stories { margin: 0 0 var(--space-3); font-size: var(--fs-sm); }
.stories h3 { margin: 0 0 var(--space-1); font-size: var(--fs-sm); font-weight: 600; color: var(--text-muted); }
.stories ul { margin: 0; padding-left: 1.1rem; }
.stories li { padding: 0.125rem 0; }
.stories a { color: var(--text); overflow-wrap: anywhere; }
.stories a:hover { color: var(--accent); }
.count { margin-left: 0.375rem; color: var(--text-muted); white-space: nowrap; }
.news { list-style: none; margin: 0; padding: 0; font-size: var(--fs-sm); border-top: 1px solid var(--border); }
.news li { display: grid; grid-template-columns: 4.5rem minmax(0, 1fr); gap: 0.625rem; padding: var(--space-2) 0; border-bottom: 1px solid var(--border); }
.date { color: var(--text-muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.body { min-width: 0; }
.body a { color: var(--text); overflow-wrap: anywhere; }
.body a:hover { color: var(--accent); }
.desc { margin: var(--space-1) 0 0; font-size: var(--fs-sm); color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.more { align-self: flex-start; margin-top: var(--space-2); min-height: 2rem; border: 0; background: none; padding: 0; font: inherit; font-size: var(--fs-sm); cursor: pointer; }
</style>
