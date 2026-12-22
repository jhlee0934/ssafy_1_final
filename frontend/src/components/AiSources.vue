<script setup>
import { aiSourcesLabel, storyCountText } from '../copy.js'

// 명세서 4.3 news-summary·news-briefing sources: AI 요약이 근거로 쓴 기사(과제 F1308).
// 요약 바로 아래 접어 둔다. 브리핑은 첫 화면에 두 시장이 나란히 놓여 펼쳐 두면 화면을 가린다
defineProps({ sources: { type: Array, default: () => [] } })
// 누른 근거 기사를 알린다. 종목을 아는 부모가 open_news로 남긴다(브리핑은 근거가 한 종목에 묶이지 않아 남기지 않는다)
const emit = defineEmits(['open'])
// 링크는 NAVER가 준 원문 주소다. javascript: 같은 주소가 섞여 와도 누를 수 없게 http(s)만 링크로 그린다
const safe = (url) => /^https?:\/\//i.test(url ?? '')
</script>

<template>
  <details v-if="sources.length" class="sources">
    <summary>{{ aiSourcesLabel(sources.length) }}</summary>
    <ul>
      <!-- 서로 다른 기사가 같은 원문 주소를 가리킬 수 있어 url을 key로 쓰지 않는다. 목록은 응답째 바뀐다 -->
      <li v-for="(s, i) in sources" :key="i">
        <a v-if="safe(s.url)" :href="s.url" target="_blank" rel="noopener noreferrer" @click="emit('open', s)">{{ s.title }}</a>
        <span v-else>{{ s.title }}</span>
        <span v-if="s.count > 1" class="count">{{ storyCountText(s.count) }}</span>
      </li>
    </ul>
  </details>
</template>

<style scoped>
.sources { margin: var(--space-1) 0 0; font-size: var(--fs-sm); }
.sources > summary { cursor: pointer; color: var(--text-muted); width: fit-content; }
.sources > summary:hover { color: var(--accent); }
.sources ul { margin: var(--space-1) 0 0; padding-left: 1.1rem; }
.sources li { padding: 0.125rem 0; }
.sources a { color: var(--text); overflow-wrap: anywhere; }
.sources a:hover { color: var(--accent); }
.count { margin-left: 0.375rem; color: var(--text-muted); white-space: nowrap; }
@media (pointer: coarse) { .sources > summary { padding: 0.75rem 0; } }
</style>
