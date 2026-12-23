<script setup>
import { computed, ref, watch } from 'vue'
import { api } from '../../api.js'
import { PERF_SUMMARY_LOADING, PERF_SUMMARY_TITLE, perfSummaryEmptyText, perfSummarySourceText, perfTag } from '../../copy.js'
import { latest } from '../../portfolio.js'

// AI 성과 요약(명세서 4.6). 성과를 새로 받을 때마다 같은 조건(p.query)으로 부른다.
// 문장이 없어도 칸을 숨기지 않고 까닭을 쓴다(AI 진단 요약과 같은 방식)
const props = defineProps({ p: { type: Object, required: true } })
// 'loading' | 응답(months: 그 요약을 부른 기간)
const state = ref('loading')
// 기간·지수를 바꾸는 동안에는 앞 요약을 흐리게 남겨 둔다. 비우면 아래 칸이 올라왔다 내려간다
const busy = ref(false)
const turn = latest()
const tag = computed(() => (state.value.lead ? perfTag(state.value) : ''))

watch(() => [props.p.perf, props.p.perfError], async ([got, error]) => {
  const token = turn.next()
  // 실패한 뒤 다시 받기 시작하면 오류만 먼저 지워지고 perf·query는 옛 조건 그대로다. 새 성과가 올 때까지 부르지 않는다
  const perf = props.p.perfBusy ? null : got
  // 이틀치가 안 되면 서버도 문장을 만들지 않는다. 부르면 성과를 한 번 더 계산하고 시간당 횟수만 준다
  const short = !!perf && perf.series.length < 2
  busy.value = !error && !!perf && !short
  if (error) state.value = { lead: null, reason: 'unavailable' }
  else if (short) state.value = { lead: null, reason: perf.series.length ? 'short_history' : 'empty' }
  else if (!perf || !state.value.lead) state.value = 'loading'
  if (error || !perf || short) return
  const { months } = props.p
  try {
    const r = await api(`/portfolio/performance/summary?${props.p.query}`)
    if (turn.isLatest(token)) state.value = { ...r, months }
  } catch {
    // 횟수 제한(429)도 칸은 남긴다
    if (turn.isLatest(token)) state.value = { lead: null, reason: 'unavailable' }
  } finally {
    if (turn.isLatest(token)) busy.value = false
  }
}, { immediate: true })
</script>

<template>
  <section aria-labelledby="perf-summary-title" :aria-busy="busy">
    <div class="section-head">
      <h2 id="perf-summary-title">{{ PERF_SUMMARY_TITLE }}</h2>
      <span v-if="tag" class="tag">{{ tag }}</span>
    </div>
    <div class="ai" :class="{ busy: busy && state !== 'loading' }">
      <p v-if="state === 'loading'" class="caption" role="status">{{ PERF_SUMMARY_LOADING }}</p>
      <template v-else-if="state.lead">
        <p class="lead">{{ state.lead }}</p>
        <ul>
          <li v-for="(line, n) in state.lines" :key="n">{{ line }}</li>
        </ul>
        <p class="caption">{{ perfSummarySourceText(state) }}</p>
      </template>
      <p v-else class="caption">{{ perfSummaryEmptyText(state.reason) }}</p>
    </div>
  </section>
</template>

<style scoped>
.section-head { margin-bottom: 0.75rem; }
.tag { padding: 0.1rem 0.45rem; background: var(--accent-soft); color: var(--accent); font-size: var(--fs-sm); font-weight: 600; }
.ai { display: flex; flex-direction: column; gap: 0.75rem; padding-left: var(--space-3); border-left: 2px solid var(--accent); transition: opacity 150ms; }
.busy { opacity: 0.5; }
.lead { margin: 0; font-weight: 600; }
ul { display: flex; flex-direction: column; gap: 0.6rem; margin: 0; padding: 0; list-style: none; font-size: var(--fs-sm); line-height: 1.6; color: var(--text-muted); }
li { position: relative; padding-left: 0.75rem; }
li::before { content: ''; position: absolute; left: 0; top: 0.65em; width: 4px; height: 4px; border-radius: 50%; background: var(--accent); }
</style>
