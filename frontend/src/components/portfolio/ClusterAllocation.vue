<script setup>
import { computed } from 'vue'
import { clusterRowText, formatPct } from '../../copy.js'
import { INDEX_GROUP, clusterBars } from '../../portfolio.js'
import Term from '../Term.vue'

// 명세서 5.3의 6번 집중 진단(2차 개편: 군집별 배분). 묶음마다 내 종목 이름과 비중(회색)·위험 기여(파랑) 막대를 나란히 두고,
// 위험 기여 막대에 투자성향 묶음 한도선을 긋는다. 군집(g-…)은 종목 묶음 화면의 그 묶음으로 잇는다
const props = defineProps({ result: { type: Object, required: true }, profileName: { type: String, required: true } })

const bars = computed(() => clusterBars(props.result, props.result.profile.cluster_limit))
// 음의 상관 자산이 있으면 위험 기여가 100%를 넘을 수 있어 눈금 끝을 고정하지 않는다
const max = computed(() => Math.max(1, ...bars.value.risk, ...bars.value.weight))
const at = (v) => `${((Math.max(0, v) / max.value) * 100).toFixed(1)}%`
const rows = computed(() => bars.value.ids.map((id, i) => ({
  id,
  // 줄이지 않은 묶음 이름은 올렸을 때(title) 보인다
  full: bars.value.names[i],
  ...clusterRowText(props.result.clusters.find((c) => c.cluster_id === id), props.result.clusters, props.result.assets),
  weight: bars.value.weight[i],
  risk: bars.value.risk[i],
  over: !bars.value.exempt[i] && bars.value.risk[i] > bars.value.limit + 1e-9,
  link: id.startsWith('g-') ? { path: '/stocks', query: { c: id } } : null,
})))
</script>

<template>
  <section v-if="result.clusters.length" class="section" aria-labelledby="cluster-alloc-title">
    <div class="section-head">
      <h2 id="cluster-alloc-title">군집별 배분</h2>
      <RouterLink to="/stocks" class="link more">종목 탭 지도에서 보기</RouterLink>
    </div>
    <div class="bars head caption" aria-hidden="true">
      <span>비중</span><span><Term k="risk_share">위험 기여</Term></span>
    </div>
    <ul class="rows">
      <li v-for="r in rows" :key="r.id" class="row">
        <div class="who">
          <RouterLink v-if="r.link" :to="r.link" class="name" :title="r.full">{{ r.name }}</RouterLink>
          <span v-else class="name">{{ r.name }}</span>
          <span v-if="r.note" class="held caption" :title="r.note">{{ r.note }}</span>
        </div>
        <div class="bars">
        <span class="mini">
          <span class="track"><span class="fill" :style="{ width: at(r.weight), background: 'var(--compare)' }"></span></span>
          <span class="num caption"><span class="sr-only">비중 </span>{{ formatPct(r.weight) }}</span>
        </span>
        <span class="mini">
          <span class="track">
            <span class="fill" :style="{ width: at(r.risk), background: 'var(--accent)' }"></span>
            <span class="limit" :style="{ left: at(bars.limit) }" aria-hidden="true"></span>
          </span>
          <span class="num strong" :class="{ over: r.over }"><span class="sr-only">위험 기여 </span>{{ formatPct(r.risk) }}<span v-if="r.over" class="sr-only">, 한도 넘음</span></span>
        </span>
        </div>
      </li>
    </ul>
    <p class="caption">세로 점선은 {{ profileName }} 묶음 한도 {{ formatPct(bars.limit) }}입니다. 빨간 숫자는 한도를 넘은 묶음입니다.<template v-if="bars.ids.includes(INDEX_GROUP)"> 시장 지수 ETF 묶음은 시장 전체에 나눠 담아 묶음 한도를 보지 않습니다.</template></p>
  </section>
</template>

<style scoped>
.more { font-size: var(--fs-sm); font-weight: 600; }
.rows { margin: 0; padding: 0; list-style: none; border-top: 1px solid var(--text); }
.row { display: flex; flex-direction: column; gap: 0.375rem; padding: 0.625rem 0; border-bottom: 1px solid var(--border); }
.bars { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: var(--space-4); }
.head { padding-bottom: var(--space-1); }
.who { display: flex; gap: var(--space-2); align-items: baseline; min-width: 0; }
.name { flex: none; font-weight: 600; font-size: var(--fs-sm); }
a.name { text-decoration: underline; text-decoration-color: var(--border); text-underline-offset: 3px; }
a.name:hover { text-decoration-color: var(--text); }
.held { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mini { display: grid; grid-template-columns: minmax(0, 1fr) 3.25rem; gap: var(--space-2); align-items: center; }
.track { position: relative; height: 0.375rem; background: var(--track); border-radius: var(--radius-pill); }
.fill { position: absolute; inset: 0 auto 0 0; border-radius: var(--radius-pill); transition: width var(--t-move) var(--ease-out); }
.limit { position: absolute; top: -0.3125rem; bottom: -0.3125rem; border-left: 2px dotted var(--ink); transition: left var(--t-move) var(--ease-out); }
.num { text-align: right; }
.strong { font-weight: 600; font-size: var(--fs-sm); }
.over { color: var(--danger); }
</style>
