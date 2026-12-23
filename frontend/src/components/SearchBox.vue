<script setup>
import { onBeforeUnmount, ref, useId, watch } from 'vue'
import { api } from '../api.js'
import { debounce, latest } from '../portfolio.js'
import { shortName } from '../stocks.js'

// 종목 검색(명세서 4.3 /instruments/search, 5.2 상단 검색창). zone이 있으면 그 입력 구역 종목만 나온다
const props = defineProps({
  zone: { type: String, default: null },
  placeholder: { type: String, default: '종목명·초성·코드·티커' },
  label: { type: String, default: '종목 검색' },
})
const emit = defineEmits(['select'])

const id = useId()
const q = ref('')
const items = ref([])
const open = ref(false)
const active = ref(-1)
const message = ref('')
const turn = latest()

async function run(text) {
  const token = turn.next()
  if (!text.trim()) {
    items.value = []
    message.value = ''
    return
  }
  const params = new URLSearchParams({ q: text })
  if (props.zone) params.set('zone', props.zone)
  try {
    const found = await api(`/instruments/search?${params}`)
    if (!turn.isLatest(token)) return
    items.value = found
    message.value = found.length ? '' : '맞는 종목이 없습니다.'
  } catch (e) {
    if (!turn.isLatest(token)) return
    items.value = []
    message.value = e.status === 503 || e.status === 0 ? '검색을 지금 쓸 수 없습니다.' : (e.detail ?? '검색하지 못했습니다.')
  }
  active.value = items.value.length ? 0 : -1
}
// 명세서 5.2: 자동완성은 200ms 디바운스
const search = debounce(run, 200)
watch(q, (text) => {
  open.value = true
  search(text)
})
onBeforeUnmount(() => search.cancel())

function pick(item) {
  emit('select', item)
  q.value = ''
  items.value = []
  message.value = ''
  open.value = false
}

function onKey(e) {
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    if (!items.value.length) return
    e.preventDefault()
    open.value = true
    const step = e.key === 'ArrowDown' ? 1 : -1
    active.value = (active.value + step + items.value.length) % items.value.length
  } else if (e.key === 'Enter') {
    // 조합 중에 고르면 입력 칸을 비운 뒤 IME가 마지막 글자를 다시 넣는다
    if (!e.isComposing && open.value && items.value[active.value]) {
      e.preventDefault()
      pick(items.value[active.value])
    }
  } else if (e.key === 'Escape') {
    open.value = false
  }
}

const MARKET = { kr: '국내', us: '미국' }
</script>

<template>
  <div class="search-box">
    <!-- v-model은 IME 조합이 끝날 때까지 값을 갱신하지 않아 '하이닉스'가 '하이닉'으로 나간다 -->
    <input :value="q" type="search" role="combobox" autocomplete="off" :placeholder="placeholder" :aria-label="label"
      :aria-expanded="open && (items.length > 0 || !!message)" :aria-controls="`${id}-list`"
      :aria-activedescendant="active >= 0 ? `${id}-${active}` : undefined"
      @input="q = $event.target.value" @keydown="onKey" @focus="open = true" @blur="open = false" />
    <ul v-show="open && (items.length || message)" :id="`${id}-list`" role="listbox" class="list">
      <li v-if="message" class="message" role="presentation">{{ message }}</li>
      <li v-for="(item, n) in items" :id="`${id}-${n}`" :key="`${item.market}:${item.symbol}`" role="option"
        :aria-selected="n === active" :class="{ active: n === active }"
        @mousedown.prevent="pick(item)" @mouseenter="active = n">
        <span class="market">{{ MARKET[item.market] }}</span>
        <!-- highlight는 API가 화면 이름을 이스케이프한 뒤 <em>만 넣은 값이다(명세서 4.3). 그 밖의 값은 v-html로 그리지 않는다 -->
        <span v-if="item.highlight" class="name" v-html="item.highlight" />
        <span v-else class="name">{{ shortName(item.name, item.market) }}</span>
        <span class="symbol">{{ item.symbol }}</span>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.search-box { position: relative; }
input {
  width: 100%; min-height: 2.25rem; padding: 0.4rem 0.75rem; border: 1px solid var(--border-control); border-radius: var(--radius-sm);
  font: inherit; color: var(--text); background: var(--background);
  transition: border-color 150ms, background-color 150ms, box-shadow 150ms;
}
input:hover { border-color: var(--border-strong); }
input:focus-visible { border-color: var(--accent); box-shadow: var(--shadow-focus); outline: none; }
/* 서랍에서는 바로 아래 구역의 제목·단추 위에 뜬다. 투명도로 나타나면(--a-pop) 그동안 두 글자가 섞여 보여 처음부터 불투명하게 띄운다 */
.list {
  position: absolute; z-index: 20; left: 0; right: 0; top: calc(100% + 6px); margin: 0; padding: 0.3rem;
  list-style: none; color: var(--text); background: var(--surface-elevated); border: 1px solid var(--border-control); border-radius: var(--radius-md);
  box-shadow: var(--shadow-pop); max-height: 20rem; overflow-y: auto;
}
li { display: flex; gap: 0.5rem; align-items: baseline; padding: 0.45rem 0.65rem; border-radius: var(--radius-sm); cursor: pointer; transition: background-color 120ms; }
/* 고른 줄은 목록 면 위에 옅은 흰색을 얹는다 */
li.active { background: rgb(255 255 255 / 0.08); }
.message { color: var(--text-muted); cursor: default; font-size: var(--fs-sm); }
.market { font-size: var(--fs-sm); color: var(--text-muted); min-width: 2rem; }
.name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
/* v-html로 넣은 <em>은 scoped 속성이 붙지 않아 :deep으로 잡는다 */
.name :deep(em) { font-style: normal; font-weight: 700; color: var(--accent); }
.symbol { font-size: var(--fs-sm); color: var(--text-muted); }
</style>
