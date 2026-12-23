<script setup>
import { computed, ref } from 'vue'
import { BUILDER_STEPS, BUILDER_TEXT } from '../../copy.js'
import { formatSeed, parseSeed } from '../../builder.js'

// 빈 포트폴리오의 첫 단계(명세서 5.3 '처음 구성'): 투자할 금액. 이미 가진 종목이 있으면 바로 편집 서랍·CSV로 간다
defineProps({ busy: { type: Boolean, default: false } })
const emit = defineEmits(['start', 'manual', 'csv'])

const PRESETS = [500, 1000, 3000, 5000]
const text = ref('')
const tried = ref(false)
const seed = computed(() => parseSeed(text.value))
const showError = computed(() => tried.value && seed.value === null)

function onInput(e) {
  text.value = formatSeed(e.target.value)
  e.target.value = text.value
}
function preset(man) {
  text.value = (man * 10_000).toLocaleString('ko-KR')
}
function submit() {
  tried.value = true
  if (seed.value !== null) emit('start', seed.value)
}
</script>

<template>
  <form class="seed" novalidate @submit.prevent="submit">
    <ol class="steps" aria-label="처음 구성 순서">
      <li v-for="(label, i) in BUILDER_STEPS" :key="label" :class="{ active: i === 0 }" :aria-current="i === 0 ? 'step' : undefined">
        <span class="num" aria-hidden="true">{{ i + 1 }}</span>
        <span>{{ label }}</span>
        <span v-if="i < BUILDER_STEPS.length - 1" class="sep" aria-hidden="true">→</span>
      </li>
    </ol>
    <div>
      <h2>{{ BUILDER_TEXT.seedTitle }}</h2>
      <p class="caption">{{ BUILDER_TEXT.seedLead }}</p>
    </div>
    <div class="row">
      <label for="seed-amount">투자할 금액</label>
      <input id="seed-amount" class="input" type="text" inputmode="numeric" autocomplete="off" placeholder="10,000,000" :value="text"
        :aria-invalid="showError ? 'true' : undefined" aria-describedby="seed-error" @input="onInput" />
      <span>원</span>
      <button type="submit" class="button" :disabled="busy">{{ busy ? '나누는 중' : '비율대로 나누기' }}</button>
    </div>
    <div class="row" role="group" aria-label="자주 쓰는 금액">
      <button v-for="p in PRESETS" :key="p" type="button" class="button secondary small" @click="preset(p)">{{ p.toLocaleString('ko-KR') }}만 원</button>
    </div>
    <p v-if="showError" id="seed-error" class="form-error" role="alert">{{ BUILDER_TEXT.seedError }}</p>
    <p class="caption bypass">
      {{ BUILDER_TEXT.bypass }}
      <button type="button" class="link inline" @click="emit('manual')">직접 입력</button> ·
      <button type="button" class="link inline" @click="emit('csv')">CSV 올리기</button>
    </p>
  </form>
</template>

<style scoped>
.seed {
  display: flex; flex-direction: column; gap: var(--space-3); margin-bottom: 1.75rem; padding: var(--space-4);
  background: var(--background); border: 1px solid var(--border-control); border-radius: var(--radius-md);
}
.steps { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); margin: 0; padding: 0; list-style: none; font-size: var(--fs-sm); color: var(--text-muted); }
.steps li { display: inline-flex; align-items: center; gap: var(--space-2); }
.steps li.active { color: var(--accent-strong); font-weight: 600; }
.num {
  display: inline-flex; align-items: center; justify-content: center; width: 1.25rem; height: 1.25rem;
  border-radius: 50%; background: var(--surface-elevated); border: 1px solid var(--border-control); color: var(--text-muted); font-size: var(--fs-sm);
}
.steps li.active .num { background: var(--accent); border-color: var(--accent); color: var(--on-accent); font-weight: 700; }
.sep { color: var(--border-strong); }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.row label { font-weight: 600; }
.input { width: 12rem; min-height: 2.5rem; font-size: var(--fs-md); text-align: right; font-variant-numeric: tabular-nums; }
.bypass { margin: 0; padding-top: var(--space-3); border-top: 1px solid var(--border); }
.inline { border: 0; background: none; padding: 0; font: inherit; cursor: pointer; text-decoration: underline; text-underline-offset: 3px; }
@media (max-width: 48rem) { .seed { padding: var(--space-3); } .input { min-height: 2.75rem; flex: 1; min-width: 9rem; } .inline { min-height: 2.75rem; } }
</style>
