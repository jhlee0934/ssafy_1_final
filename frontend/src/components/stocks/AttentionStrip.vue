<script setup>
import { RouterLink } from 'vue-router'
import { attentionText } from '../../copy.js'
import { shortName } from '../../stocks.js'

// 명세서 5.2: 목록 위쪽 관심도 랭킹. 응답은 목록 화면이 받아 관심도 열과 함께 쓴다
defineProps({
  ranking: { type: Object, required: true },
})
// as_of는 집계 창의 끝(KST ISO). 분까지만 쓴다
const when = (iso) => iso.slice(0, 16).replace('T', ' ')
</script>

<template>
  <section class="card strip" aria-labelledby="attention-title">
    <div class="card-head">
      <h2 id="attention-title">관심도 랭킹</h2>
      <span class="as-of">{{ when(ranking.as_of) }} 기준 · 뉴스 기사 수</span>
    </div>
    <ol>
      <li v-for="(r, n) in ranking.results" :key="`${r.market}:${r.symbol}`">
        <span class="rank">{{ n + 1 }}</span>
        <RouterLink :to="`/stocks/${r.market}/${r.symbol}`" class="name">{{ shortName(r.name, r.market) ?? r.symbol }}</RouterLink>
        <span class="detail">{{ attentionText(r) }}</span>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.strip .as-of { margin: 0; }
ol { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(14rem, 1fr)); gap: var(--space-2) var(--space-3); }
li { display: grid; grid-template-columns: 1.5rem 1fr; column-gap: var(--space-1); font-size: var(--fs-sm); }
.rank { grid-row: span 2; font-weight: 600; color: var(--text-muted); font-variant-numeric: tabular-nums; }
.name { font-weight: 600; color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.detail { font-size: var(--fs-xs); color: var(--text-muted); }
</style>
