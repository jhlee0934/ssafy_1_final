<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import mark from '../assets/pago-mark.svg'
import { seeded, starField } from '../clusters.js'
import { BRAND_MEANING, HOME_PRINCIPLES, HOME_TAGLINE } from '../copy.js'

// 로그인·가입 화면의 틀: 종목 묶음 지도와 같은 하늘(성운·별) 위에 서비스 소개와 유리 카드를 둔다(명세서 5.2, 사용자 결정 2026-12-22).
// 첫 화면이 없어져 서비스가 무엇인지 알릴 곳이 여기뿐이다
defineProps({ title: { type: String, required: true } })

const stage = ref(null)
const size = reactive({ w: 0, h: 0 })
let observer
onMounted(() => {
  // 가입 폼이 길면 판이 창보다 커진다. 하늘이 판 전체를 덮게 판의 실제 크기를 따른다
  observer = new ResizeObserver(([e]) => Object.assign(size, { w: Math.round(e.contentRect.width), h: Math.round(e.contentRect.height) }))
  observer.observe(stage.value)
})
onBeforeUnmount(() => observer?.disconnect())

const stars = computed(() => starField(size.w, size.h))

// 파고(波高): 로고의 물결과 그 높이를 재는 세로선을 화면 폭으로 늘려 깐다. 가장 높은 마루 하나에만 자를 댄다
const wave = computed(() => {
  const { w, h } = size
  const base = h - Math.min(110, h * 0.14)
  const rnd = seeded(11)
  const n = Math.max(3, Math.round(w / 170))
  const step = w / n
  const peak = Math.min(n - 2, Math.round(n * 0.3))
  let d = `M0 ${base}`
  let crest
  for (let i = 0; i < n; i++) {
    // 좁은 화면에서는 마루가 바늘처럼 서지 않게 물결 폭에 맞춰 높이를 줄인다
    const amp = i === peak ? Math.min(120, h * 0.16, step * 0.7) : Math.min(14 + rnd() * 34, step * 0.3)
    const x0 = i * step
    d += ` C${x0 + step * 0.3} ${base} ${x0 + step * 0.32} ${base - amp} ${x0 + step * 0.5} ${base - amp} C${x0 + step * 0.68} ${base - amp} ${x0 + step * 0.7} ${base} ${x0 + step} ${base}`
    if (i === peak) crest = { x: x0 + step * 0.5, y: base - amp }
  }
  return { d, base, crest }
})
</script>

<template>
  <div ref="stage" class="stage">
    <svg v-if="size.w" class="sky" :width="size.w" :height="size.h" aria-hidden="true">
      <defs>
        <radialGradient id="auth-neb-0" cx="50%" cy="50%" r="50%">
          <stop offset="0" class="neb-0" stop-opacity="0.22" /><stop offset="1" class="neb-0" stop-opacity="0" />
        </radialGradient>
        <radialGradient id="auth-neb-1" cx="50%" cy="50%" r="50%">
          <stop offset="0" class="neb-1" stop-opacity="0.12" /><stop offset="1" class="neb-1" stop-opacity="0" />
        </radialGradient>
      </defs>
      <ellipse :cx="size.w * 0.42" :cy="size.h * 0.45" :rx="size.w * 0.38" :ry="size.h * 0.42" fill="url(#auth-neb-0)" />
      <ellipse :cx="size.w * 0.7" :cy="size.h * 0.75" :rx="size.w * 0.3" :ry="size.h * 0.3" fill="url(#auth-neb-1)" />
      <circle v-for="(s, i) in stars" :key="i" class="star" :class="{ tw: s.tw }" :cx="s.x" :cy="s.y" :r="s.r" :opacity="s.o" :style="s.tw" />
      <path class="swell" :d="wave.d" />
      <g class="ruler">
        <line :x1="wave.crest.x" :y1="wave.crest.y + 10" :x2="wave.crest.x" :y2="wave.base" />
        <line :x1="wave.crest.x - 5" :y1="wave.crest.y + 10" :x2="wave.crest.x + 5" :y2="wave.crest.y + 10" />
        <line :x1="wave.crest.x - 5" :y1="wave.base" :x2="wave.crest.x + 5" :y2="wave.base" />
      </g>
      <text class="wave-label" :x="wave.crest.x" :y="wave.crest.y - 10" text-anchor="middle">{{ BRAND_MEANING }}</text>
    </svg>
    <div class="grid">
      <section class="intro" aria-labelledby="intro-title">
        <p class="brand-big"><img :src="mark" alt="" width="48" height="48" /><span class="ko">파고</span><span class="en" aria-hidden="true">PAGO</span></p>
        <h1 id="intro-title">{{ HOME_TAGLINE }}</h1>
        <ul>
          <li v-for="p in HOME_PRINCIPLES" :key="p.title">{{ p.text }}</li>
        </ul>
      </section>
      <section class="glass card" aria-labelledby="auth-title">
        <h2 id="auth-title">{{ title }}</h2>
        <slot />
      </section>
    </div>
  </div>
</template>

<style scoped>
/* 판은 창 높이를 채우고 내용이 길면 따라 자란다(height가 아니라 min-height). 하늘이 넘치는 부분만 자른다 */
.stage { position: relative; min-height: 100dvh; overflow: hidden; background: var(--surface); color: var(--text); }
.sky { position: absolute; inset: 0; display: block; }
.neb-0 { stop-color: var(--map-neb-1); }
.neb-1 { stop-color: var(--map-neb-2); }
.star { fill: var(--map-star); }
.swell { fill: none; stroke: var(--accent); stroke-opacity: 0.55; stroke-width: 1.5; }
.ruler line { stroke: var(--asset-cash); stroke-width: 1.5; stroke-linecap: round; }
.wave-label { font-size: var(--fs-sm); fill: var(--text-muted); }
@keyframes tw { 0%, 100% { opacity: 0.15; } 50% { opacity: 0.95; } }
.tw { animation: tw 5s ease-in-out infinite; }

/* 아래 여백은 물결과 그 이름표가 카드에 가리지 않게 비워 둔 자리다. 낮은 창에서 30vh가 물결 높이(약 160px)보다 작아지지 않게 바닥을 둔다 */
.grid {
  position: relative; z-index: 1; display: grid; grid-template-columns: minmax(0, 1fr) 24rem; gap: var(--space-4) 4rem; align-items: center;
  max-width: 64rem; min-height: 100dvh; margin: 0 auto; padding: 3rem var(--space-4) max(30vh, 11rem);
}
.brand-big { display: flex; align-items: center; gap: 0.75rem; margin: 0 0 var(--space-4); }
.brand-big .ko { font-weight: 700; letter-spacing: -0.02em; }
.brand-big .en { font-size: var(--fs-sm); font-weight: 600; letter-spacing: 0.2em; color: var(--text-muted); }
.intro h1 { max-width: 26rem; margin: 0 0 var(--space-3); line-height: 1.6; text-wrap: pretty; }
.intro ul { max-width: 26rem; margin: 0; padding: 0; list-style: none; color: var(--text-muted); }
.intro li { padding: 0.625rem 0; border-top: 1px solid var(--map-line); text-wrap: pretty; }

/* 지도의 유리 패널과 같은 면. 안의 입력 칸 테두리(--border)와 단차(--background)는 유리 위에서 보이게 밝힌다 */
.glass {
  background: var(--map-panel); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px); border: 1px solid var(--map-line);
  --border: rgb(255 255 255 / 0.28); --background: rgb(255 255 255 / 0.06);
}
.card { padding: 1.5rem; }
.card h2 { margin: 0 0 var(--space-3); }
.card :slotted(p.muted) { margin: var(--space-3) 0 0; }
.card :slotted(p.muted + p.muted) { margin-top: var(--space-1); }

@media (max-width: 48rem) {
  .grid { grid-template-columns: minmax(0, 1fr); align-items: start; padding: var(--space-4) var(--space-3) 16rem; }
  .brand-big { margin-bottom: var(--space-3); }
}
@media (prefers-reduced-motion: reduce) { .tw { animation: none; } }
</style>
