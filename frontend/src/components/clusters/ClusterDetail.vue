<script setup>
import { computed, ref, watch } from 'vue'
import { BUILDER_TEXT, CLUSTER_ADD_NOTE, CLUSTER_STATS_TITLE, ROLE_NAMES, clusterAddPicked, clusterStats, formatKrwKo, formatPct, membersNote, volStep } from '../../copy.js'
import { memberRows, pickedItems } from '../../clusters.js'
import { shortName } from '../../stocks.js'

const props = defineProps({
  found: { type: Object, default: null },
  held: { type: Object, default: undefined },
  // 묶음 트리의 기준일(화면에 쓸 글자). 중앙값·어제 등락이 언제 것인지 밝힌다(명세서 5.5)
  asOf: { type: String, default: '' },
  // 보유를 불러오는 중이면 담기를 막는다: 끝난 load가 담아 둔 종목을 넣은 뒤 주 화면의 load가 저장본으로 덮어 사라진다
  busy: { type: Boolean, default: false },
  // 처음 구성(mode=builder)의 장바구니에 담긴 키. 있으면 고르는 즉시 담기고, 묶음을 옮겨도 남는다
  cart: { type: Set, default: null },
})

// open: 종목 이름 누르기. 주소는 화면이 만든다(고른 묶음을 남긴 채 상세로 가야 '목록'으로 돌아올 때 이 묶음이 남는다)
// toggle: 처음 구성에서 종목 하나 담기·빼기
const emit = defineEmits(['add', 'open', 'toggle'])

const rows = computed(() => (props.found ? memberRows(props.found.child, props.held) : null))
const keyOf = (s) => `${s.market}:${s.symbol}`
// 고른 종목 키. 다른 묶음의 종목이 섞여 담기지 않게 묶음이 바뀌면 비운다
const picked = ref([])
watch(() => props.found?.child.id, () => { picked.value = [] })
// 보유는 평가 결과로 늦게 올 수 있다. 고른 뒤 보유로 밝혀지면 체크된 채 잠긴 칸이 남지 않게 뺀다
watch(rows, (r) => {
  const held = new Set((r?.members ?? []).filter((m) => m.held).map(keyOf))
  if (picked.value.some((k) => held.has(k))) picked.value = picked.value.filter((k) => !held.has(k))
})
const items = computed(() => (rows.value ? pickedItems(rows.value.members, picked.value) : []))
const label = (s) => shortName(s.name, s.market) || s.symbol
</script>

<template>
  <section class="section detail" aria-labelledby="cluster-detail-title">
    <!-- 묶음을 고를 때마다 소속 종목 목록까지 읽어 주지 않게 이름 줄만 알린다 -->
    <div aria-live="polite">
      <h2 id="cluster-detail-title">{{ found ? found.child.name : '묶음 정보' }}</h2>
      <p class="sub">{{ found ? `상위 묶음 ${found.parent.name}` : '지도의 원이나 묶음 고르기 상자에서 묶음을 고르세요.' }}</p>
    </div>
    <template v-if="found">
      <dl class="facts">
        <div v-if="found.child.hub"><dt>중심 종목</dt><dd><button type="button" class="name-btn" @click="emit('open', found.child.hub)">{{ label(found.child.hub) }}</button></dd></div>
        <div><dt>종목 수</dt><dd>국내 {{ found.child.markets.kr }} · 미국 {{ found.child.markets.us }}</dd></div>
      </dl>
      <!-- 묶음 숫자 세 칸(명세서 5.2). 지도 원의 색은 변동성 단계라 그 칸에만 색 견본을 단다 -->
      <h3>{{ CLUSTER_STATS_TITLE }}<span v-if="asOf" class="as-of"> · {{ asOf }} 기준</span></h3>
      <dl class="stats">
        <div v-for="s in clusterStats(found.child)" :key="s.key" class="stat">
          <dt>{{ s.label }}</dt>
          <dd class="value">
            <span v-if="s.key === 'sigma' && volStep(found.child.sigma)" class="dot swatch" :class="`grade-${volStep(found.child.sigma)}`" :style="{ background: `var(--grade-${volStep(found.child.sigma)})` }" />{{ s.value }}
          </dd>
          <dd class="note">{{ s.note }}</dd>
        </div>
      </dl>
      <!-- 내 종목이 든 묶음이면 내 위험에서 이 묶음이 차지하는 몫이 이 칸의 주인공 숫자다 -->
      <div v-if="held?.riskShare != null" class="mine">
        <p class="hero-label">내 포트폴리오 위험 기여</p>
        <p class="hero">{{ formatPct(held.riskShare).replace('%', '') }}<span class="unit">%</span></p>
      </div>

      <h3>소속 종목</h3>
      <ul class="members">
        <li v-for="m in rows.members" :key="keyOf(m)">
          <!-- 이미 가진 종목은 담아도 표에 더해지지 않으므로(add가 건너뛴다) 고를 수 없게 둔다 -->
          <button v-if="cart" type="button" class="button small secondary" :aria-pressed="cart.has(keyOf(m))" :aria-label="`${label(m)} ${BUILDER_TEXT.pick}`"
            @click="emit('toggle', m)">{{ cart.has(keyOf(m)) ? '빼기' : BUILDER_TEXT.pick }}</button>
          <input v-else v-model="picked" type="checkbox" class="pick" :value="keyOf(m)" :disabled="m.held" :aria-label="`${label(m)} 고르기`" />
          <button type="button" class="name-btn" @click="emit('open', m)">{{ label(m) }}</button>
          <span v-if="ROLE_NAMES[m.role]" class="chip">{{ ROLE_NAMES[m.role] }}</span>
          <span v-if="m.held" class="chip held">{{ cart ? '담음' : '보유' }}</span>
          <span v-if="cart && m.price_krw" class="price">{{ formatKrwKo(m.price_krw) }}</span>
        </li>
      </ul>
      <div v-if="!cart" class="add">
        <button type="button" class="button small secondary" :disabled="!items.length || busy" @click="emit('add', items)">{{ clusterAddPicked(items.length) }}</button>
        <p class="sub">{{ CLUSTER_ADD_NOTE }}</p>
      </div>
      <p v-if="membersNote(rows.members.length, found.child.size)" class="sub">{{ membersNote(rows.members.length, found.child.size) }}</p>
      <template v-if="rows.others.length">
        <h3>목록 밖 내 종목</h3>
        <ul class="members">
          <li v-for="o in rows.others" :key="`${o.market}:${o.symbol}`">
            <button type="button" class="name-btn" @click="emit('open', o)">{{ label(o) }}</button> <span class="chip held">보유</span>
          </li>
        </ul>
      </template>
    </template>
  </section>
</template>

<style scoped>
.detail h3 { margin: var(--space-3) 0 var(--space-1); }
.detail h2 { margin: 0; }
.as-of { font-weight: 400; color: var(--text-muted); }
.sub { margin: 0; font-size: var(--fs-sm); color: var(--text-muted); }
.facts { display: flex; flex-wrap: wrap; gap: var(--space-1) var(--space-3); margin: var(--space-2) 0 0; font-size: var(--fs-sm); }
.facts div { display: flex; gap: var(--space-1); }
.facts dt { color: var(--text-muted); white-space: nowrap; }
.facts dd { margin: 0; }
.stats { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-2); margin: 0; }
.stat { display: flex; flex-direction: column; gap: 0.125rem; padding: 0.625rem 0.75rem; background: rgb(255 255 255 / 0.03); border: 1px solid var(--border); border-radius: var(--radius-md); min-width: 0; }
.stat dt { font-size: var(--fs-sm); color: var(--text-muted); white-space: nowrap; }
.stat dd { margin: 0; }
.stat .value { font-size: var(--fs-md); font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }
.stat .note { font-size: var(--fs-sm); color: var(--text-muted); }
.mine { margin-top: var(--space-3); }
.mine p { margin: 0; }
.dot { display: inline-block; width: 0.625rem; height: 0.625rem; border-radius: 50%; margin-right: var(--space-1); }
.members { margin: 0; padding: 0; list-style: none; font-size: var(--fs-sm); border-top: 1px solid var(--border); }
.members li { display: flex; align-items: center; gap: var(--space-1); padding: 0.375rem 0; border-bottom: 1px solid var(--border); }
.chip.held { background: var(--text); color: var(--surface); }
.price { margin-left: auto; color: var(--text-muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.pick { margin: 0; width: 1rem; height: 1rem; flex: none; }
.name-btn { padding: 0; border: 0; background: none; font: inherit; color: var(--text); cursor: pointer; text-align: left; transition: color 150ms; }
.name-btn:hover { color: var(--accent); }
@media (max-width: 48rem) { .name-btn { min-height: 2.75rem; } }
.add { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-1) var(--space-2); margin: var(--space-2) 0; }
</style>
