<script setup>
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api } from '../api.js'
import ClusterDetail from '../components/clusters/ClusterDetail.vue'
import ClusterZoomMap from '../components/clusters/ClusterZoomMap.vue'
import { clusterMap, findCluster, heldByCluster, heldClusters, heldStatus, shouldLoadHoldings } from '../clusters.js'
import {
  CLUSTER_INTRO, CLUSTER_LOGIN_HINT, CLUSTER_SCOPE_NOTE, CLUSTER_UNAVAILABLE, FALLBACK_BRANCH_NOTE, MARKET_NAMES, clusterOption,
  formatPct,
} from '../copy.js'
import { useAuthStore } from '../stores/auth.js'
import { usePortfolioStore } from '../stores/portfolio.js'
import { shortName } from '../stocks.js'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const portfolio = usePortfolioStore()
const tree = ref(null)
const error = ref(null)

const held = computed(() => (auth.user ? heldByCluster(portfolio.result) : new Map()))
// 배치는 트리에만 달려 있어 보유가 늦게 와도 다시 계산하지 않는다
const map = computed(() => (tree.value ? clusterMap(tree.value) : null))
const chips = computed(() => (tree.value ? heldClusters(tree.value, held.value) : []))
const status = computed(() => heldStatus(portfolio, chips.value))
const selected = computed(() => route.query.c ?? null)
// 달마다 다시 나뉘어 옛 주소의 묶음이 없으면 고르지 않은 상태로 둔다
const found = computed(() => (tree.value && selected.value ? findCluster(tree.value, selected.value) : null))

const zoomMap = ref(null)
// replace: 묶음을 여러 번 골라도 뒤로 가기 기록이 쌓이지 않는다
function select(id) {
  if (id && id === selected.value) zoomMap.value?.refocus()
  else router.replace({ query: { ...route.query, c: id || undefined } })
}

onMounted(async () => {
  if (shouldLoadHoldings(auth.user, portfolio.dirty)) portfolio.load()
  try {
    tree.value = await api('/clusters/tree')
  } catch (e) {
    error.value = e.status === 503 ? CLUSTER_UNAVAILABLE : e.detail ?? '군집 정보를 불러오지 못했습니다.'
  }
})

const to = (s) => `/stocks/${s.market}/${s.symbol}`
const label = (s) => shortName(s.name, s.market) || s.symbol
</script>

<template>
  <div class="page">
    <header class="page-head">
      <div>
        <h1>같이 움직이는 종목 묶음</h1>
        <p class="muted">{{ CLUSTER_INTRO }}</p>
      </div>
      <p v-if="tree" class="as-of">군집 기준일 {{ tree.as_of }}</p>
    </header>

    <p v-if="error" class="form-error" role="alert">{{ error }}</p>
    <p v-else-if="!tree" class="muted">불러오는 중…</p>

    <template v-if="tree">
      <section class="card controls" aria-label="묶음 고르기">
        <label class="pick">
          <span>묶음 고르기</span>
          <select :value="found ? selected : ''" @change="select($event.target.value)">
            <option value="">고르지 않음</option>
            <optgroup v-for="p in tree.parents" :key="p.id" :label="p.name">
              <option v-for="c in p.children" :key="c.id" :value="c.id">{{ clusterOption(c) }}</option>
            </optgroup>
          </select>
        </label>
        <div v-if="auth.user" class="mine">
          <!-- 위험 기여는 포트폴리오마다 따로 계산한 값이라 합치지 않고, 지금 고른 포트폴리오 기준임을 밝힌다.
               불러오는 중에는 고른 포트폴리오가 먼저 바뀌어 칩이 아직 앞 포트폴리오 것일 수 있어 이름을 숨긴다 -->
          <span class="mine-title">내 종목이 든 묶음<template v-if="portfolio.current && !portfolio.loading"> · {{ portfolio.current.name }} 기준<template v-if="portfolio.dirty">(저장 전 편집 포함)</template></template></span>
          <span v-if="status === 'loading'" class="muted">불러오는 중…</span>
          <span v-else-if="status === 'error'" class="muted">{{ portfolio.error }}</span>
          <span v-else-if="status === 'none'" class="muted">없음</span>
          <button v-for="c in status === 'list' ? chips : []" :key="c.id" type="button" class="held-chip" :aria-pressed="c.id === selected" @click="select(c.id)">
            {{ c.name }}<template v-if="c.riskShare != null"> · 위험 {{ formatPct(c.riskShare) }}</template>
          </button>
        </div>
        <p v-else class="muted">{{ CLUSTER_LOGIN_HINT }}</p>
      </section>

      <div class="body">
        <ClusterZoomMap v-if="map" ref="zoomMap" :map="map" :held="held" :selected="found ? selected : null" @select="select" />
        <p v-else class="card muted">지금 보여 줄 묶음이 없습니다.</p>
        <ClusterDetail :found="found" :held="found ? held.get(found.child.id) : undefined" />
      </div>

      <section v-if="tree.fallback.length" class="card" aria-labelledby="fallback-title">
        <h2 id="fallback-title">업종 묶음</h2>
        <p class="muted note">{{ FALLBACK_BRANCH_NOTE }}</p>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr><th scope="col" class="keep">시장</th><th scope="col" class="keep">업종</th><th scope="col" class="num">종목 수</th><th scope="col">대표 종목</th></tr>
            </thead>
            <tbody>
              <tr v-for="f in tree.fallback" :key="f.id">
                <td class="keep">{{ MARKET_NAMES[f.market] }}</td>
                <th scope="row" class="keep">{{ f.sector }}</th>
                <td class="num">{{ f.size }}</td>
                <td class="tops">
                  <template v-for="(s, i) in f.top" :key="`${s.market}:${s.symbol}`">{{ i ? ', ' : '' }}<RouterLink :to="to(s)">{{ label(s) }}</RouterLink></template>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <p class="muted">{{ CLUSTER_SCOPE_NOTE }}</p>
    </template>
  </div>
</template>

<style scoped>
.controls { display: flex; flex-wrap: wrap; align-items: flex-end; gap: var(--space-3); }
.pick { display: flex; flex-direction: column; gap: var(--space-1); min-width: 0; max-width: 100%; font-size: var(--fs-xs); color: var(--text-muted); }
/* 묶음 이름이 길어 상자가 내용 폭으로 늘어나면 좁은 화면에서 카드를 넘는다 */
.pick select { width: 22rem; max-width: 100%; }
.mine { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.mine-title { font-size: var(--fs-xs); color: var(--text-muted); }
.held-chip { padding: var(--space-1) var(--space-2); border: 1px solid var(--border); border-radius: 999px; background: var(--surface); font: inherit; font-size: var(--fs-sm); color: var(--text); cursor: pointer; }
.held-chip[aria-pressed='true'] { border-color: var(--accent); color: var(--accent); font-weight: 600; }
.body { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); gap: var(--space-3); align-items: start; }
.note { margin: 0 0 var(--space-2); }
.tops { font-size: var(--fs-sm); }
/* 대표 종목 칸이 길어 남는 폭을 다 가져가면 시장·업종이 한 글자씩 줄바꿈된다 */
.keep { white-space: nowrap; }
@media (hover: hover) {
  .held-chip:hover { border-color: var(--accent); }
}
@media (max-width: 48rem) {
  .body { grid-template-columns: minmax(0, 1fr); }
}
</style>
