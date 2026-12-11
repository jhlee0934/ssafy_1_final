<script setup>
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { ROLE_NAMES, clusterScoreText, formatPct, gradeOf, membersNote } from '../../copy.js'
import { memberRows } from '../../clusters.js'
import { shortName } from '../../stocks.js'

const props = defineProps({
  found: { type: Object, default: null },
  held: { type: Object, default: undefined },
})

const rows = computed(() => (props.found ? memberRows(props.found.child, props.held) : null))
const to = (s) => `/stocks/${s.market}/${s.symbol}`
const label = (s) => shortName(s.name, s.market) || s.symbol
</script>

<template>
  <section class="section detail" aria-labelledby="cluster-detail-title">
    <!-- 묶음을 고를 때마다 소속 종목 목록까지 읽어 주지 않게 이름 줄만 알린다 -->
    <div aria-live="polite">
      <h2 id="cluster-detail-title">{{ found ? found.child.name : '묶음 정보' }}</h2>
      <p class="sub">{{ found ? `상위 묶음 ${found.parent.name}` : '지도의 원이나 위 고르기 상자에서 묶음을 고르세요.' }}</p>
    </div>
    <template v-if="found">
      <dl class="facts">
        <div v-if="found.child.hub"><dt>중심 종목</dt><dd><RouterLink :to="to(found.child.hub)">{{ label(found.child.hub) }}</RouterLink></dd></div>
        <div><dt>종목 수</dt><dd>국내 {{ found.child.markets.kr }} · 미국 {{ found.child.markets.us }}</dd></div>
      </dl>
      <p class="score">
        <span v-if="found.child.score !== null" class="dot swatch" :class="`grade-${gradeOf(found.child.score)}`" :style="{ background: `var(--grade-${gradeOf(found.child.score)})` }" />
        {{ clusterScoreText(found.child.score, found.child.score_n) }}
      </p>
      <!-- 내 종목이 든 묶음이면 내 위험에서 이 묶음이 차지하는 몫이 이 칸의 주인공 숫자다 -->
      <div v-if="held?.riskShare != null" class="mine">
        <p class="hero-label">내 포트폴리오 위험 기여</p>
        <p class="hero">{{ formatPct(held.riskShare).replace('%', '') }}<span class="unit">%</span></p>
      </div>

      <h3>소속 종목</h3>
      <ul class="members">
        <li v-for="m in rows.members" :key="`${m.market}:${m.symbol}`">
          <RouterLink :to="to(m)">{{ label(m) }}</RouterLink>
          <span v-if="ROLE_NAMES[m.role]" class="chip">{{ ROLE_NAMES[m.role] }}</span>
          <span v-if="m.held" class="chip held">보유</span>
        </li>
      </ul>
      <p v-if="membersNote(rows.members.length, found.child.size)" class="sub">{{ membersNote(rows.members.length, found.child.size) }}</p>
      <template v-if="rows.others.length">
        <h3>목록 밖 내 종목</h3>
        <ul class="members">
          <li v-for="o in rows.others" :key="`${o.market}:${o.symbol}`">
            <RouterLink :to="to(o)">{{ label(o) }}</RouterLink> <span class="chip held">보유</span>
          </li>
        </ul>
      </template>
    </template>
  </section>
</template>

<style scoped>
.detail h3 { margin: var(--space-3) 0 var(--space-1); }
.detail h2 { margin: 0; }
.sub { margin: 0; font-size: var(--fs-sm); color: var(--text-muted); }
.facts { display: flex; flex-wrap: wrap; gap: var(--space-1) var(--space-3); margin: var(--space-2) 0 0; font-size: var(--fs-sm); }
.facts div { display: flex; gap: var(--space-1); }
.facts dt { color: var(--text-muted); white-space: nowrap; }
.facts dd { margin: 0; }
.score { margin: var(--space-2) 0 0; font-size: var(--fs-sm); }
.mine { margin-top: var(--space-3); }
.mine p { margin: 0; }
.dot { display: inline-block; width: 0.625rem; height: 0.625rem; border-radius: 50%; margin-right: var(--space-1); }
.members { margin: 0; padding: 0; list-style: none; font-size: var(--fs-sm); border-top: 1px solid var(--border); }
.members li { display: flex; align-items: center; gap: var(--space-1); padding: 0.375rem 0; border-bottom: 1px solid var(--border); }
.chip.held { background: var(--text); color: var(--surface); }
</style>
