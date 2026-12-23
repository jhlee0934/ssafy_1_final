<script setup>
import SmoothFold from '../SmoothFold.vue'
import { ref } from 'vue'
import { cardRelation, displayScore, formatKrw, formatQuantity, gradeOf } from '../../copy.js'
import { assetKey } from '../../portfolio.js'
import { usePortfolioStore } from '../../stores/portfolio.js'
import GradeLabel from '../GradeLabel.vue'
import RecommendReasons from '../RecommendReasons.vue'

// 설계 4.4: 채우기 칸의 카드 한 장. 빼기·바꾸기는 고른 카드 목록으로 조정안을 다시 부른다
const props = defineProps({ card: { type: Object, required: true }, alternatives: { type: Array, required: true } })
const store = usePortfolioStore()
const picking = ref(false)
const key = assetKey(props.card)

function swap(alt) {
  picking.value = false
  store.swapCard(key, alt)
}
</script>

<template>
  <article class="pcard">
    <div class="top">
      <div>
        <h4>{{ card.name?.trim() || card.symbol }}</h4>
        <p class="rel">{{ cardRelation(card) }}</p>
      </div>
      <p class="amount num">{{ formatQuantity(card.quantity) }}주 · +{{ formatKrw(card.amount_krw) }}</p>
    </div>
    <p class="scores">
      <span v-if="card.recommend" class="chip">추천 점수 {{ Math.round(card.recommend.total) }}</span>
      <span v-if="card.score != null" class="chip">종목 위험 점수 {{ displayScore(card.score) }} · <GradeLabel :grade="gradeOf(card.score)" /></span>
    </p>
    <!-- 카드 최대 8장의 근거를 다 펼치면 채우기 칸만 길어져 영수증 두 칸을 나란히 읽기 어렵다. 처음엔 접어 둔다 -->
    <SmoothFold v-if="card.recommend?.situations?.length" plain>
      <template #summary>근거 보기</template>
      <RecommendReasons :recommend="card.recommend" :seed="`${key}:${card.recommend.as_of}`" :note="false" />
    </SmoothFold>
    <div class="acts">
      <button type="button" class="button secondary small" :disabled="store.proposing" @click="store.removeCard(key)">빼기</button>
      <button v-if="alternatives.length" type="button" class="button secondary small" :disabled="store.proposing"
        :aria-expanded="picking" @click="picking = !picking">바꾸기</button>
    </div>
    <ul v-if="picking" class="alts" aria-label="바꿔 넣을 후보">
      <li v-for="a in alternatives" :key="assetKey(a)">
        <button type="button" class="alt" :disabled="store.proposing" @click="swap(a)">
          <span>{{ a.name || a.symbol }}</span>
          <span class="muted">{{ a.cluster_name }}<template v-if="a.recommend"> · 추천 점수 {{ Math.round(a.recommend.total) }}</template></span>
        </button>
      </li>
    </ul>
  </article>
</template>

<style scoped>
.pcard { display: flex; flex-direction: column; gap: var(--space-2); padding: 0.75rem var(--space-3); background: var(--surface-elevated); border: 1px solid var(--border-control); border-radius: var(--radius-md); }
.top { display: flex; justify-content: space-between; gap: var(--space-3); align-items: flex-start; }
h4 { margin: 0; font-size: var(--fs-md); font-weight: 600; }
p { margin: 0; }
.rel { font-size: var(--fs-sm); color: var(--text-muted); }
.amount { font-variant-numeric: tabular-nums; white-space: nowrap; font-weight: 600; }
.scores { display: flex; gap: var(--space-1); flex-wrap: wrap; }
.acts { display: flex; gap: var(--space-2); }
.alts { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: var(--space-1); }
.alt { width: 100%; display: flex; justify-content: space-between; gap: var(--space-2); padding: 0.35rem 0.6rem; background: var(--background); border: 1px solid var(--border-control); border-radius: var(--radius-sm); cursor: pointer; font: inherit; text-align: left; transition: border-color 150ms, background-color 150ms; }
.alt:hover, .alt:focus-visible { border-color: var(--accent); background: var(--surface-hover); }
.muted { font-size: var(--fs-sm); color: var(--text-muted); }
</style>
