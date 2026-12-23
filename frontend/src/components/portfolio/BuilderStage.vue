<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { SEED_MIN, formatSeed, parseSeed } from '../../builder.js'
import { BUILDER_STEPS, BUILDER_TEXT, NEW_MONEY_TEXT, assetLabel, formatKrwKo, formatQuantity, moveText, newMoneyChange, settleText } from '../../copy.js'
import { confirmBuilderLeave } from '../../leave.js'
import { assetKey } from '../../portfolio.js'
import { useAuthStore } from '../../stores/auth.js'
import { useBuilderStore } from '../../stores/builder.js'
import { usePortfolioStore } from '../../stores/portfolio.js'
import DiagnosisDecisionBar from './DiagnosisDecisionBar.vue'
import HoldingsTreemap from './HoldingsTreemap.vue'
import TreemapCompareStage from './TreemapCompareStage.vue'

// 처음 구성의 판(명세서 5.3): 정한 비율로 나눈 트리맵, 채권 기본값, 저장. 저장 전에는 편집 표를 건드리지 않는다.
// 추가 투자(builder.held)도 같은 판을 쓴다: 가진 자산은 고정이고 새 돈 몫만 고친다
defineProps({ profileName: { type: String, required: true } })
const emit = defineEmits(['explore'])
const builder = useBuilderStore()
const auth = useAuthStore()

// 체크 상자는 스토어 값을 바로 바꾸므로 여기서 새로고침용 저장을 맡는다
watch(() => builder.saveRatiosToProfile, () => builder.persist())

const blocked = ref(false)
const heldQty = computed(() => Object.fromEntries((builder.held ?? []).map((h) => [h.key, h.quantity])))
const budget = computed(() => ({
  ...builder.mapBudget, unallocatedStockKrw: builder.unallocatedStockKrw, blocked: blocked.value,
  // 이미 가진 종목을 더 담은 칸은 끌지 않는다: 가진 수량 아래로도 줄어들 수 있어, 더할 수량은 종목 탭에서 고친다
  maxQty: Object.fromEntries(builder.cart.filter((i) => !(i.key in heldQty.value)).map((i) => [i.key, builder.resizeMax(i)])),
  from: { ...builder.resizedFrom, ...heldQty.value },
  removable: builder.held ? [...builder.cart, ...builder.starterBonds].map((i) => i.key) : undefined,
}))
const portfolio = usePortfolioStore()
const change = computed(() => (builder.held && builder.evaluation && portfolio.result ? newMoneyChange(portfolio.result.sigma_p, builder.evaluation.sigma_p) : null))
const stop = () => (builder.cart.length ? confirmBuilderLeave(builder) : builder.reset())
// 담은 주식은 장바구니에서 빼고, 채권 칸은 '담지 않음'으로 바꾼다(아래 상자에서 다시 고를 수 있다)
const onDiscard = (key) => (builder.has(key) ? builder.remove(key) : builder.setBond(null))
const onRatio = ({ edge, pct }) => { blocked.value = builder.setEdge(edge, pct) }
// 금액만 고치는 칸. 담은 종목과 비율은 그대로 둔다(설계 2026-12-23-treemap-resize)
const seedText = ref(null)
const seedError = ref(null)
const seedInput = ref(null)
const seedButton = ref(null)
async function openSeed() {
  seedText.value = builder.seedKrw.toLocaleString('ko-KR')
  seedError.value = null
  await nextTick()
  seedInput.value?.select()
}
async function closeSeed() {
  builder.error = null
  seedText.value = null
  await nextTick()
  seedButton.value?.focus()
}
function onSeed(e) {
  seedText.value = formatSeed(e.target.value)
  e.target.value = seedText.value
}
function submitSeed() {
  builder.error = null
  const seed = parseSeed(seedText.value, builder.held ? 1 : SEED_MIN)
  seedError.value = seed === null ? (builder.held ? NEW_MONEY_TEXT.invalid : BUILDER_TEXT.seedError) : null
  if (seed !== null && (seed === builder.seedKrw || builder.setSeed(seed))) closeSeed()
}
const bond = computed(() => builder.starterBonds[0] ?? null)
const note = computed(() => settleText({ unallocated: builder.unallocatedStockKrw, over: builder.overStockKrw, cash: builder.finalCashKrw + (heldQty.value['cash:KRW'] ?? 0) }))
const comparing = computed(() => ['morphing', 'split'].includes(builder.comparePhase))
// 비교를 닫아 사라지는 때에도 불릴 수 있어 갈라지는 중일 때만 넘긴다
const onSplit = () => { if (builder.comparePhase === 'morphing') builder.comparePhase = 'split' }
const lineOf = (key) => {
  const m = builder.moves.find((x) => x.key === key)
  return m ? moveText(m) : BUILDER_TEXT.hoverHint
}
const loading = computed(() => builder.comparePhase === 'loading')
const ratiosChanged = computed(() => {
  const mine = auth.user?.allocation
  return !!mine && ['stock', 'bond', 'cash'].some((g) => mine[g] !== builder.ratios[g])
})
</script>

<template>
  <!-- 비교로 넘어갈 때 뿌리 요소가 바뀌면 주 화면의 등장 효과(PortfolioView .left > *)가 다시 걸려 판이 잠깐 사라진다. 한 겹 감싸 뿌리를 지킨다 -->
  <div>
  <div v-if="comparing">
    <TreemapCompareStage :profile-name="profileName" :before="builder.beforeResult" :after="builder.activeResult" :before-name="BUILDER_TEXT.mine" :after-name="builder.choiceName"
      :line-of="lineOf" :split="builder.comparePhase === 'split'" @split="onSplit" />
    <DiagnosisDecisionBar v-if="builder.comparePhase === 'split'">
      <template #ratio>
        <label v-if="ratiosChanged" class="caption"><input v-model="builder.saveRatiosToProfile" type="checkbox" /> {{ BUILDER_TEXT.saveRatios }}</label>
      </template>
    </DiagnosisDecisionBar>
  </div>
  <div v-else class="stage">
    <div v-if="!builder.held" class="guide">
      <ol class="steps" aria-label="처음 구성 순서">
        <li v-for="(label, i) in BUILDER_STEPS" :key="label" :class="{ done: i < 2, active: i === 2 }" :aria-current="i === 2 ? 'step' : undefined">
          <span class="num" aria-hidden="true">{{ i + 1 }}</span>
          <span>{{ label }}</span>
          <span v-if="i < BUILDER_STEPS.length - 1" class="sep" aria-hidden="true">→</span>
        </li>
      </ol>
      <p class="guide-note">{{ builder.cart.length ? BUILDER_TEXT.slotDoneGuide : BUILDER_TEXT.slotGuide }}</p>
    </div>
    <HoldingsTreemap embedded fill :reserve="builder.held ? 190 : 235" :title="builder.held ? NEW_MONEY_TEXT.open : '처음 구성'" :result="builder.mapResult" :budget="budget" :profile-name="profileName"
      @ratio="onRatio" @explore="emit('explore', $event)"
      @resize="builder.resize($event.key, $event.quantity, $event.base)" @discard="onDiscard">
      <template #head>
        <form v-if="seedText !== null" class="seed-edit" novalidate @submit.prevent="submitSeed" @keydown.esc="closeSeed">
          <label for="seed-edit" class="sr-only">{{ builder.held ? NEW_MONEY_TEXT.label : '투자할 금액' }}</label>
          <input id="seed-edit" ref="seedInput" class="input" type="text" inputmode="numeric" autocomplete="off" :value="seedText"
            :aria-invalid="seedError ? 'true' : undefined" :aria-describedby="seedError ? 'seed-edit-error' : undefined" @input="onSeed" />
          <span>원</span>
          <button type="submit" class="button small">바꾸기</button>
          <button type="button" class="button small secondary" @click="closeSeed">취소</button>
          <span v-if="seedError" id="seed-edit-error" class="form-error" role="alert">{{ seedError }}</span>
        </form>
        <span v-else class="caption">{{ builder.held ? '새 돈' : '총' }} {{ formatKrwKo(builder.seedKrw) }} <button ref="seedButton" type="button" class="link inline" @click="openSeed">금액 고치기</button></span>
      </template>
    </HoldingsTreemap>
    <div class="row">
      <!-- 예산을 다 채우면 빈 칸이 없거나 아주 작아, 담은 종목을 고치러 갈 길을 따로 둔다 -->
      <button v-if="builder.held || builder.cart.length" type="button" class="button small secondary" @click="emit('explore', $event.currentTarget.getBoundingClientRect())">{{ builder.cart.length ? '담은 주식 고치기' : NEW_MONEY_TEXT.pick }}</button>
      <label for="builder-bond">채권</label>
      <select id="builder-bond" :value="builder.bondKey ?? ''" @change="builder.setBond($event.target.value)">
        <option v-for="(b, i) in builder.bondQuotes" :key="assetKey(b)" :value="assetKey(b)">{{ assetLabel(b) }}{{ i === 0 ? ` · ${BUILDER_TEXT.bondBadge}` : '' }}</option>
        <option value="">{{ builder.held ? NEW_MONEY_TEXT.bondNone : BUILDER_TEXT.bondNone }}</option>
      </select>
      <span class="caption">{{ bond ? `${formatQuantity(bond.quantity)}주 · ${formatKrwKo(builder.allocatedBondKrw)}` : '0주' }}</span>
    </div>
    <p v-if="builder.notice" class="caption" role="status">{{ builder.notice }}</p>
    <p v-if="builder.error" class="form-error" role="alert">{{ builder.error }}</p>
    <div class="save">
      <div>
        <p class="note" role="status">{{ note }}</p>
        <p v-if="change" class="note">{{ change }}</p>
        <p v-if="builder.held" class="caption">{{ NEW_MONEY_TEXT.saveNote }}</p>
        <label v-if="ratiosChanged && !builder.held" class="caption"><input v-model="builder.saveRatiosToProfile" type="checkbox" /> {{ BUILDER_TEXT.saveRatios }}</label>
      </div>
      <div class="acts">
        <!-- 진단의 조정안은 가진 종목을 줄이는 안이라 추가 투자에는 두지 않는다 -->
        <button v-if="builder.held" type="button" class="button secondary" :disabled="builder.saving" @click="stop">{{ NEW_MONEY_TEXT.stop }}</button>
        <button v-else type="button" class="button" :disabled="loading || builder.saving" @click="builder.diagnose()">{{ loading ? BUILDER_TEXT.diagnosing : BUILDER_TEXT.diagnose }}</button>
        <button type="button" class="button" :class="{ secondary: !builder.held }" :disabled="loading || builder.saving" @click="builder.settle()">{{ builder.saving ? '저장 중' : builder.held ? NEW_MONEY_TEXT.save : '이 구성으로 저장' }}</button>
      </div>
    </div>
  </div>
  </div>
</template>

<style scoped>
.stage { display: flex; flex-direction: column; gap: var(--space-3); }
.guide { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-2) var(--space-3); padding: var(--space-2) var(--space-3); background: var(--background); border: 1px solid var(--border); border-radius: var(--radius-sm); }
.steps { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); margin: 0; padding: 0; list-style: none; font-size: var(--fs-sm); color: var(--text-muted); }
.steps li { display: inline-flex; align-items: center; gap: var(--space-2); }
.steps li.active { color: var(--accent-strong); font-weight: 600; }
.num {
  display: inline-flex; align-items: center; justify-content: center; width: 1.25rem; height: 1.25rem;
  border-radius: 50%; background: var(--surface-elevated); border: 1px solid var(--border-control); color: var(--text-muted); font-size: var(--fs-sm);
}
.steps li.done .num { border-color: var(--accent); color: var(--accent); }
.steps li.active .num { background: var(--accent); border-color: var(--accent); color: var(--on-accent); font-weight: 700; }
.sep { color: var(--border-strong); }
.guide-note { margin: 0; font-size: var(--fs-sm); color: var(--text); }
.seed-edit { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.seed-edit .input { width: 11rem; text-align: right; font-variant-numeric: tabular-nums; }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2) 0.75rem; }
.row label { font-weight: 600; font-size: var(--fs-sm); }
.row select { max-width: 100%; }
.save { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-2) var(--space-3); padding-top: var(--space-3); border-top: 1px solid var(--border); }
.note { margin: 0; font-size: var(--fs-sm); }
.acts { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.inline { border: 0; background: none; padding: 0; font: inherit; cursor: pointer; text-decoration: underline; text-underline-offset: 3px; }
</style>
