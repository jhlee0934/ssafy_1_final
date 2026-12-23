<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { formatSeed, parseSeed } from '../../builder.js'
import { BUILDER_TEXT, assetLabel, formatKrwKo, formatQuantity, moveText, settleText } from '../../copy.js'
import { assetKey } from '../../portfolio.js'
import { useAuthStore } from '../../stores/auth.js'
import { useBuilderStore } from '../../stores/builder.js'
import DiagnosisDecisionBar from './DiagnosisDecisionBar.vue'
import HoldingsTreemap from './HoldingsTreemap.vue'
import TreemapCompareStage from './TreemapCompareStage.vue'

// 처음 구성의 판(명세서 5.3): 정한 비율로 나눈 트리맵, 채권 기본값, 저장. 저장 전에는 편집 표를 건드리지 않는다
defineProps({ profileName: { type: String, required: true } })
const emit = defineEmits(['explore'])
const builder = useBuilderStore()
const auth = useAuthStore()

// 체크 상자는 스토어 값을 바로 바꾸므로 여기서 새로고침용 저장을 맡는다
watch(() => builder.saveRatiosToProfile, () => builder.persist())

const blocked = ref(false)
const budget = computed(() => ({
  ratios: builder.ratios, amounts: builder.budget, unallocatedStockKrw: builder.unallocatedStockKrw, minStock: builder.minStockPct, blocked: blocked.value,
  maxQty: Object.fromEntries(builder.cart.map((i) => [i.key, builder.resizeMax(i)])),
  from: builder.resizedFrom,
}))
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
  const seed = parseSeed(seedText.value)
  seedError.value = seed === null ? BUILDER_TEXT.seedError : null
  if (seed !== null && (seed === builder.seedKrw || builder.setSeed(seed))) closeSeed()
}
const bond = computed(() => builder.starterBonds[0] ?? null)
const note = computed(() => settleText({ unallocated: builder.unallocatedStockKrw, over: builder.overStockKrw, cash: builder.finalCashKrw }))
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
    <HoldingsTreemap embedded fill :reserve="190" title="처음 구성" :result="builder.mapResult" :budget="budget" :profile-name="profileName"
      @ratio="onRatio" @explore="emit('explore', $event)"
      @resize="builder.resize($event.key, $event.quantity, $event.base)" @discard="onDiscard">
      <template #head>
        <form v-if="seedText !== null" class="seed-edit" novalidate @submit.prevent="submitSeed" @keydown.esc="closeSeed">
          <label for="seed-edit" class="sr-only">투자할 금액</label>
          <input id="seed-edit" ref="seedInput" class="input" type="text" inputmode="numeric" autocomplete="off" :value="seedText"
            :aria-invalid="seedError ? 'true' : undefined" :aria-describedby="seedError ? 'seed-edit-error' : undefined" @input="onSeed" />
          <span>원</span>
          <button type="submit" class="button small">바꾸기</button>
          <button type="button" class="button small secondary" @click="closeSeed">취소</button>
          <span v-if="seedError" id="seed-edit-error" class="form-error" role="alert">{{ seedError }}</span>
        </form>
        <span v-else class="caption">총 {{ formatKrwKo(builder.seedKrw) }} <button ref="seedButton" type="button" class="link inline" @click="openSeed">금액 고치기</button></span>
      </template>
    </HoldingsTreemap>
    <div class="row">
      <!-- 예산을 다 채우면 빈 칸이 없거나 아주 작아, 담은 종목을 고치러 갈 길을 따로 둔다 -->
      <button v-if="builder.cart.length" type="button" class="button small secondary" @click="emit('explore', $event.currentTarget.getBoundingClientRect())">담은 주식 고치기</button>
      <label for="builder-bond">채권</label>
      <select id="builder-bond" :value="builder.bondKey ?? ''" @change="builder.setBond($event.target.value)">
        <option v-for="(b, i) in builder.bondQuotes" :key="assetKey(b)" :value="assetKey(b)">{{ assetLabel(b) }}{{ i === 0 ? ` · ${BUILDER_TEXT.bondBadge}` : '' }}</option>
        <option value="">{{ BUILDER_TEXT.bondNone }}</option>
      </select>
      <span class="caption">{{ bond ? `${formatQuantity(bond.quantity)}주 · ${formatKrwKo(builder.allocatedBondKrw)}` : '0주' }}</span>
    </div>
    <p v-if="builder.notice" class="caption" role="status">{{ builder.notice }}</p>
    <p v-if="builder.error" class="form-error" role="alert">{{ builder.error }}</p>
    <div class="save">
      <div>
        <p class="note" role="status">{{ note }}</p>
        <label v-if="ratiosChanged" class="caption"><input v-model="builder.saveRatiosToProfile" type="checkbox" /> {{ BUILDER_TEXT.saveRatios }}</label>
      </div>
      <div class="acts">
        <button type="button" class="button" :disabled="loading || builder.saving" @click="builder.diagnose()">{{ loading ? BUILDER_TEXT.diagnosing : BUILDER_TEXT.diagnose }}</button>
        <button type="button" class="button secondary" :disabled="loading || builder.saving" @click="builder.settle()">{{ builder.saving ? '저장 중' : '이 구성으로 저장' }}</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.stage { display: flex; flex-direction: column; gap: var(--space-3); }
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
