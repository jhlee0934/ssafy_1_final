<script setup>
import { ref, watch } from 'vue'
import { api } from '../../api.js'
import { logOpen } from '../../events.js'
import { latest } from '../../portfolio.js'
import { SCREEN_TEXT, LOADING, kstDate } from '../../copy.js'
import { newsError } from '../../stocks.js'
import { useAuthStore } from '../../stores/auth.js'

// 명세서 5.4 뉴스. 대시보드 본문과 따로 받아 뉴스 검색 서버가 꺼져도 다른 카드를 막지 않는다
const props = defineProps({
  market: { type: String, required: true },
  symbol: { type: String, required: true },
})
const auth = useAuthStore()
const items = ref(null)
const error = ref(null)
const turn = latest()

async function load() {
  const token = turn.next()
  items.value = error.value = null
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
  <section class="section ruled" aria-labelledby="news-title">
    <h2 id="news-title">최근 뉴스</h2>
    <p v-if="error" class="empty">{{ error }}</p>
    <span v-else-if="!items" class="skeleton" style="height: 6rem" role="status" :aria-label="LOADING"></span>
    <p v-else-if="!items.length" class="empty">{{ SCREEN_TEXT.newsEmpty }}</p>
    <ul v-else class="news">
      <li v-for="n in items" :key="n.doc_id">
        <span class="date">{{ kstDate(n.published_at) }}</span>
        <div class="body">
          <a :href="n.url" target="_blank" rel="noopener noreferrer" @click="open(n)">{{ n.title }}</a>
          <p v-if="n.description" class="desc">{{ n.description }}</p>
        </div>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.news { list-style: none; margin: 0; padding: 0; font-size: var(--fs-sm); border-top: 1px solid var(--border); }
.news li { display: grid; grid-template-columns: 4.5rem minmax(0, 1fr); gap: 0.625rem; padding: var(--space-2) 0; border-bottom: 1px solid var(--border); }
.date { color: var(--text-muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.body { min-width: 0; }
.body a { color: var(--text); overflow-wrap: anywhere; }
.body a:hover { color: var(--accent); }
.desc { margin: var(--space-1) 0 0; font-size: var(--fs-sm); color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
