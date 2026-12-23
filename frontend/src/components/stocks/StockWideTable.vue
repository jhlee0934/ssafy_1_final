<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AttentionStrip from './AttentionStrip.vue'
import BranchBars from './BranchBars.vue'
import GradeLabel from '../GradeLabel.vue'
import SentimentStrip from '../SentimentStrip.vue'
import StarButton from '../StarButton.vue'
import StockLogo from '../StockLogo.vue'
import Term from '../Term.vue'
import { SCREEN_TEXT, FLAG_TEXT, GRADE_NAMES, US_PRICE_BRANCH_NOTE, displayScore, formatKrw, largeKrw, gradeOf } from '../../copy.js'
import { BRANCHES, SECTORS, SORT_COLUMNS, ZONES, nextSort, orderOf, shortName, sortOf } from '../../stocks.js'

// 종목 탭의 '표로 넓게'(명세서 5.2 /stocks): 사이드바를 넓게 펴면 필터와 모든 열이 있는 표를 보인다.
// 목록은 사이드바(StockPaneList)가 한 번 받아 압축 목록과 함께 쓰고, 여기는 주소의 조건을 고치기만 한다
const props = defineProps({
  data: { type: Object, required: true },
  loading: { type: Boolean, default: false },
  // 보유 종목인지(행 → 참거짓). 압축 목록과 같은 판단을 쓴다
  isHeld: { type: Function, default: () => false },
  // GET /ranking/attention 응답. 검색 서버가 꺼졌으면 null이라 띠를 숨기고 열은 '-'
  ranking: { type: Object, default: null },
})
const emit = defineEmits(['open'])

const MARKETS = [{ value: '', label: '전체 시장' }, { value: 'kr', label: '국내' }, { value: 'us', label: '미국' }]
const FLAG_SHORT = { new_listing: '신규 상장', insufficient: '자료 부족', suspended: '체결 없음' }

const route = useRoute()
const router = useRouter()

const filters = computed(() => ({
  market: route.query.market ?? '',
  zone: route.query.zone ?? '',
  sector: route.query.sector ?? '',
  grade: route.query.grade ?? '',
  sort: sortOf(route.query),
  order: orderOf(route.query),
}))
const hasUs = computed(() => props.data.results.some((r) => r.market === 'us'))

function setFilter(key, value) {
  const query = { ...route.query, [key]: value || undefined }
  delete query.page
  router.replace({ query })
}
// push: 뒤로 가기가 이전 정렬로 돌아간다. 쪽 번호는 새 정렬의 첫 쪽으로
function sortBy(key) {
  const query = { ...route.query, ...nextSort(filters.value, key) }
  delete query.page
  for (const k of ['sort', 'order']) if (query[k] === undefined) delete query[k]
  router.push({ query })
}
// 방향은 기호 대신 글자로 쓴다(명세서 5.5)
const arrow = (key) => (filters.value.sort === key ? (filters.value.order === 'asc' ? ' 낮은 순' : ' 높은 순') : '')
const ariaSort = (key) => (filters.value.sort === key ? (filters.value.order === 'asc' ? 'ascending' : 'descending') : undefined)

const attentionRatios = computed(() => new Map((props.ranking?.results ?? []).map((r) => [`${r.market}:${r.symbol}`, r.ratio])))
const attentionOf = (r) => attentionRatios.value.get(`${r.market}:${r.symbol}`) ?? null
</script>

<template>
  <div class="wide">
    <SentimentStrip />
    <AttentionStrip v-if="ranking?.results?.length" :ranking="ranking" />

    <form class="filters" @submit.prevent>
      <label>시장
        <select :value="filters.market" @change="setFilter('market', $event.target.value)">
          <option v-for="m in MARKETS" :key="m.value" :value="m.value">{{ m.label }}</option>
        </select>
      </label>
      <label>유형
        <select :value="filters.zone" @change="setFilter('zone', $event.target.value)">
          <option v-for="z in ZONES" :key="z.value" :value="z.value">{{ z.label }}</option>
        </select>
      </label>
      <label>업종
        <select :value="filters.sector" @change="setFilter('sector', $event.target.value)">
          <option value="">전체 업종</option>
          <option v-for="s in SECTORS" :key="s" :value="s">{{ s }}</option>
        </select>
      </label>
      <label>등급
        <select :value="filters.grade" @change="setFilter('grade', $event.target.value)">
          <option value="">전체 등급</option>
          <option v-for="(g, i) in GRADE_NAMES" :key="g" :value="String(i + 1)">{{ g }}</option>
        </select>
      </label>
      <!-- 머리글 정렬만으로는 정렬할 수 있다는 것이 잘 보이지 않아 같은 상태를 쓰는 버튼을 위에도 둔다 -->
      <div class="sort-pick">
        <span id="wide-sort-label">정렬</span>
        <div v-slide class="seg" role="group" aria-labelledby="wide-sort-label">
          <button v-for="c in SORT_COLUMNS" :key="c.key" type="button" :aria-pressed="filters.sort === c.key" @click="sortBy(c.key)">{{ c.label }}<span class="dir">{{ arrow(c.key) }}</span></button>
        </div>
      </div>
    </form>

    <template v-if="data.results.length">
    <!-- 읽는 법은 표를 밀어내지 않게 풀이로 접어 둔다 -->
    <p class="caption help"><Term :text="hasUs ? `${SCREEN_TEXT.scoreLegend} ${US_PRICE_BRANCH_NOTE}` : SCREEN_TEXT.scoreLegend">점수와 막대 읽는 법</Term></p>
    <div class="table-scroll">
      <table class="data-table list" :aria-busy="loading">
        <thead>
          <tr>
            <th scope="col" class="logo-col"><span class="sr-only">로고</span></th>
            <!-- 별은 행 머리(th) 밖 칸에 둔다. 안에 두면 스크린리더가 칸마다 버튼 이름까지 행 머리로 읽는다 -->
            <th scope="col" class="star-col"><span class="sr-only">즐겨찾기</span></th>
            <th scope="col">종목</th><th scope="col">업종</th>
            <th scope="col" class="num" :aria-sort="ariaSort('score')"><button type="button" class="sort" @click="sortBy('score')">{{ SORT_COLUMNS[0].label }}<span class="dir" aria-hidden="true">{{ arrow('score') }}</span></button></th>
            <!-- 요인 이름은 행마다 쓰지 않고 머리에 한 번, 아래 막대 넷과 같은 4칸 격자로 맞춘다(BranchBars compact) -->
            <th scope="col" class="factors-head">
              <Term k="risk_factors">세부 요인</Term>
              <span class="factor-names" aria-hidden="true"><span v-for="b in BRANCHES" :key="b.key">{{ b.short }}</span></span>
            </th>
            <th v-for="c in SORT_COLUMNS.slice(1)" :key="c.key" scope="col" class="num" :aria-sort="ariaSort(c.key)">
              <button type="button" class="sort" @click="sortBy(c.key)">{{ c.label }}<span class="dir" aria-hidden="true">{{ arrow(c.key) }}</span></button>
            </th>
            <th scope="col">표시</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in data.results" :key="`${r.market}:${r.symbol}`">
            <td class="logo-col"><StockLogo :market="r.market" :symbol="r.symbol" /></td>
            <td class="star-col"><StarButton :market="r.market" :symbol="r.symbol" :name="shortName(r.name, r.market)" /></td>
            <th scope="row">
              <button type="button" class="name" :title="shortName(r.name, r.market) !== r.name ? r.name : undefined" :aria-label="shortName(r.name, r.market)" @click="emit('open', r)">{{ shortName(r.name, r.market) }}</button>
              <span class="code">{{ r.market === 'kr' ? '국내' : '미국' }} · {{ r.symbol }}</span>
            </th>
            <td class="sector">{{ r.is_etf ? 'ETF' : (r.sector ?? '-') }}</td>
            <td class="num">
              <template v-if="r.total !== null">
                <strong>{{ displayScore(r.total) }}</strong>
                <GradeLabel class="grade" :grade="gradeOf(r.total)" />
              </template>
              <span v-else class="muted">없음</span>
            </td>
            <td><BranchBars :score="r" compact /></td>
            <td class="num"><span v-if="r.value_krw != null" :title="formatKrw(r.value_krw)">{{ largeKrw(r.value_krw) }}</span><template v-else>-</template></td>
            <!-- 랭킹은 상위 10만 준다(feed/es.py TOP). 나머지의 '-'가 '자료 없음'으로 읽히지 않게 이유를 붙인다 -->
            <td class="num"><template v-if="attentionOf(r) != null">{{ attentionOf(r).toFixed(1) }}배</template><span v-else :title="ranking ? '관심도 상위 10에 들지 않음' : undefined">-</span></td>
            <td>
              <span v-if="isHeld(r)" class="chip flag">보유</span>
              <span v-for="f in r.flags" :key="f" class="chip flag" :title="FLAG_TEXT[f]">{{ FLAG_SHORT[f] ?? f }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    </template>
  </div>
</template>

<style scoped>
.help { align-self: flex-start; }
.wide { display: flex; flex-direction: column; gap: var(--space-3); animation: var(--a-fade); }
.filters { display: flex; gap: var(--space-2); flex-wrap: wrap; align-items: flex-end; }
.filters label, .sort-pick { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--fs-sm); color: var(--text-muted); }
.dir { font-weight: 400; }
.list[aria-busy='true'] { opacity: 0.6; }
.list th, .list td { padding-top: var(--space-2); padding-bottom: var(--space-2); vertical-align: middle; }
.list tbody th { font-weight: 400; max-width: 16rem; }
.factors-head { vertical-align: bottom; }
.factor-names { display: grid; grid-template-columns: repeat(4, 1fr); gap: var(--space-1); min-width: 12rem; margin-top: 0.125rem; font-weight: 400; }
.list .logo-col { width: 1.75rem; padding-right: 0; }
.list .star-col { width: 2rem; padding-right: 0; }
.name { display: block; max-width: 100%; padding: 0; border: 0; background: none; font: inherit; font-weight: 600; color: var(--text); text-align: left; cursor: pointer;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; transition: color 150ms; }
.name:hover { color: var(--accent); }
.code { font-size: var(--fs-sm); color: var(--text-muted); }
.grade { display: block; font-size: var(--fs-sm); color: var(--text-muted); }
.sector { white-space: nowrap; }
.sort { padding: 0; border: 0; background: none; font: inherit; color: inherit; cursor: pointer; white-space: nowrap; }
.sort:hover { color: var(--text); }
.flag { margin: 0 var(--space-1) var(--space-1) 0; }
.flag[title] { cursor: help; }
@media (max-width: 48rem) {
  .name, .sort { min-height: 2.75rem; }
}
</style>
