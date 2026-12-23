<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import mark from '../assets/pago-mark.svg'
import { seeded, starField } from '../clusters.js'
import { BRAND_MEANING, HOME_PRINCIPLES, HOME_TAGLINE } from '../copy.js'

// 로그인·가입 화면의 틀: 종목 묶음 지도와 같은 하늘(성운·별)과 살아 숨 쉬는 파고(波高) 물결 VFX 위에 서비스 소개와 유리 카드를 둔다(명세서 5.2).
// 첫 화면이 없어져 서비스가 무엇인지 알릴 곳이 여기뿐이다
defineProps({ title: { type: String, required: true } })

const stage = ref(null)
const size = reactive({ w: 0, h: 0 })
const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
const phase = ref(0)
let observer
let raf = 0
let lastAt = 0

function tick(now) {
  // 물결은 초당 30프레임으로 부드럽게 출렁이게 계산해 CPU 부담을 줄인다
  if (now - lastAt >= 33) {
    lastAt = now
    phase.value = now / 1000
  }
  raf = requestAnimationFrame(tick)
}

onMounted(() => {
  observer = new ResizeObserver(([e]) => Object.assign(size, { w: Math.round(e.contentRect.width), h: Math.round(e.contentRect.height) }))
  observer.observe(stage.value)
  if (!reduceMotion) raf = requestAnimationFrame(tick)
})
onBeforeUnmount(() => {
  observer?.disconnect()
  cancelAnimationFrame(raf)
})

const stars = computed(() => starField(size.w, size.h))

// 파고(波高): 세 겹의 물결(배경 너울·중간 간섭파·주 파고)과 가장 높은 마루의 실시간 높이 자.
// t(초)에 따라 물결 마루가 자연스럽게 숨 쉬며 오르내리고, 자와 이름표가 마루 높이를 부드럽게 따라간다
const wave = computed(() => {
  const { w, h } = size
  const t = phase.value
  const base = h - Math.min(110, h * 0.14)
  const rnd = seeded(11)
  const n = Math.max(3, Math.round(w / 170))
  const step = w / n
  const peak = Math.min(n - 2, Math.round(n * 0.3))
  const amps = Array.from({ length: n }, (_, i) => (
    i === peak ? Math.min(120, h * 0.16, step * 0.7) : Math.min(14 + rnd() * 34, step * 0.3)
  ))

  let d = `M0 ${base}`
  let crest = { x: step * 0.5, y: base - 40 }
  for (let i = 0; i < n; i++) {
    const sway = Math.sin(t * 1.35 + i * 1.15) * (i === peak ? 0.14 : 0.24)
    const amp = Math.max(8, amps[i] * (1 + sway))
    const x0 = i * step
    d += ` C${x0 + step * 0.3} ${base} ${x0 + step * 0.32} ${base - amp} ${x0 + step * 0.5} ${base - amp} C${x0 + step * 0.68} ${base - amp} ${x0 + step * 0.7} ${base} ${x0 + step} ${base}`
    if (i === peak) crest = { x: x0 + step * 0.5, y: base - amp }
  }
  const area = `${d} L${w} ${h} L0 ${h} Z`

  // 뒤쪽 두 겹은 부드러운 연속 사인 파형으로 주 파고와 교차하며 깊이를 만든다
  const buildSine = (count, heightScale, speed, offset, yShift) => {
    const segs = Math.max(24, Math.round(w / 32))
    let line = ''
    for (let i = 0; i <= segs; i++) {
      const x = (i / segs) * w
      const rad = (i / segs) * Math.PI * 2 * count + t * speed + offset
      const y = base + yShift - (Math.sin(rad) * 0.5 + 0.5) * heightScale - Math.sin(rad * 0.5 - t * speed * 0.7) * heightScale * 0.28
      line += `${i === 0 ? 'M' : ' L'}${x.toFixed(1)} ${y.toFixed(1)}`
    }
    return { line, fill: `${line} L${w} ${h} L0 ${h} Z` }
  }
  const back = buildSine(2.2, Math.min(54, h * 0.08), -0.45, 0.8, 12)
  const mid = buildSine(3.1, Math.min(36, h * 0.055), 0.75, 2.4, 4)
  return { d, area, base, crest, back, mid }
})

// 물결 마루 근처에서 은은하게 피어오르는 발광 물보라 입자
const motes = computed(() => {
  const { w, h } = size
  if (!w) return []
  const rnd = seeded(29)
  const base = h - Math.min(110, h * 0.14)
  return Array.from({ length: 18 }, (_, i) => ({
    x: rnd() * w,
    y: base - 10 - rnd() * Math.min(100, h * 0.14),
    r: 0.9 + rnd() * 1.6,
    style: { animationDelay: `-${(rnd() * 6).toFixed(1)}s`, animationDuration: `${(3.8 + rnd() * 3.4).toFixed(1)}s` },
    bright: i % 3 === 0,
  }))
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
        <linearGradient id="wave-fill-back" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" class="w-deep" stop-opacity="0.22" />
          <stop offset="1" class="w-deep" stop-opacity="0.02" />
        </linearGradient>
        <linearGradient id="wave-fill-mid" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" class="w-mid" stop-opacity="0.18" />
          <stop offset="1" class="w-mid" stop-opacity="0" />
        </linearGradient>
        <linearGradient id="wave-fill-main" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" class="w-accent" stop-opacity="0.2" />
          <stop offset="0.55" class="w-deep" stop-opacity="0.08" />
          <stop offset="1" class="w-deep" stop-opacity="0" />
        </linearGradient>
        <linearGradient id="wave-beam" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" class="w-accent" stop-opacity="0.25" />
          <stop offset="0.5" class="w-white" stop-opacity="0.95" />
          <stop offset="1" class="w-accent" stop-opacity="0.25" />
        </linearGradient>
        <filter id="wave-glow" x="-10%" y="-80%" width="120%" height="260%">
          <feGaussianBlur stdDeviation="5" />
        </filter>
      </defs>
      <ellipse :cx="size.w * 0.42" :cy="size.h * 0.45" :rx="size.w * 0.38" :ry="size.h * 0.42" fill="url(#auth-neb-0)" />
      <ellipse :cx="size.w * 0.7" :cy="size.h * 0.75" :rx="size.w * 0.3" :ry="size.h * 0.3" fill="url(#auth-neb-1)" />
      <circle v-for="(s, i) in stars" :key="i" class="star" :class="{ tw: s.tw }" :cx="s.x" :cy="s.y" :r="s.r" :opacity="s.o" :style="s.tw" />

      <!-- 뒤쪽 두 겹의 너울(깊이감과 바다 호흡) -->
      <path :d="wave.back.fill" fill="url(#wave-fill-back)" />
      <path class="swell-back" :d="wave.back.line" />
      <path :d="wave.mid.fill" fill="url(#wave-fill-mid)" />
      <path class="swell-mid" :d="wave.mid.line" />

      <!-- 주 파고 물결 + 하단 채움 + 외곽 발광 + 흐르는 마루 광선 -->
      <path :d="wave.area" fill="url(#wave-fill-main)" />
      <path class="swell-aura" :d="wave.d" filter="url(#wave-glow)" />
      <path class="swell" :d="wave.d" />
      <path class="swell-shimmer" :d="wave.d" stroke="url(#wave-beam)" />

      <!-- 물보라 발광 입자 -->
      <circle v-for="(m, i) in motes" :key="`m${i}`" class="mote" :class="{ bright: m.bright }" :cx="m.x" :cy="m.y" :r="m.r" :style="m.style" />

      <g class="ruler">
        <line :x1="wave.crest.x" :y1="wave.crest.y + 10" :x2="wave.crest.x" :y2="wave.base" />
        <line :x1="wave.crest.x - 5" :y1="wave.crest.y + 10" :x2="wave.crest.x + 5" :y2="wave.crest.y + 10" />
        <line :x1="wave.crest.x - 5" :y1="wave.base" :x2="wave.crest.x + 5" :y2="wave.base" />
        <circle class="crest-dot" :cx="wave.crest.x" :cy="wave.crest.y" r="3" />
      </g>
      <text class="wave-label" :x="wave.crest.x" :y="wave.crest.y - 12" text-anchor="middle">{{ BRAND_MEANING }}</text>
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
.w-deep { stop-color: var(--asset-stock); }
.w-mid { stop-color: var(--map-neb-2); }
.w-accent { stop-color: var(--accent); }
.w-white { stop-color: var(--map-white); }
.star { fill: var(--map-star); }

.swell-back { fill: none; stroke: var(--asset-stock); stroke-opacity: 0.32; stroke-width: 1; }
.swell-mid { fill: none; stroke: var(--map-neb-2); stroke-opacity: 0.35; stroke-width: 1.2; }
.swell-aura { fill: none; stroke: var(--accent); stroke-opacity: 0.48; stroke-width: 4; animation: aura-pulse 5s ease-in-out infinite; }
.swell { fill: none; stroke: var(--accent); stroke-opacity: 0.68; stroke-width: 1.6; }
.swell-shimmer {
  fill: none; stroke-width: 2.2; stroke-linecap: round;
  stroke-dasharray: 120 980;
  animation: wave-beam 7.5s linear infinite;
}
.crest-dot { fill: var(--map-white); opacity: 0.9; animation: crest-ping 3.2s ease-in-out infinite; }
.mote { fill: var(--accent); opacity: 0; animation: mote-rise 5s ease-in-out infinite; }
.mote.bright { fill: var(--map-white); }

.ruler line { stroke: var(--asset-cash); stroke-width: 1.5; stroke-linecap: round; }
.wave-label { font-size: var(--fs-sm); fill: var(--text-muted); }

@keyframes tw { 0%, 100% { opacity: 0.15; } 50% { opacity: 0.95; } }
@keyframes aura-pulse { 0%, 100% { opacity: 0.32; } 50% { opacity: 0.68; } }
@keyframes crest-ping { 0%, 100% { opacity: 0.55; } 50% { opacity: 1; } }
@keyframes wave-beam { from { stroke-dashoffset: 1100; } to { stroke-dashoffset: 0; } }
@keyframes mote-rise {
  0% { opacity: 0; transform: translateY(10px) scale(0.7); }
  35% { opacity: 0.65; }
  80% { opacity: 0.25; }
  100% { opacity: 0; transform: translateY(-28px) scale(1.1); }
}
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
  background: var(--map-panel); backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px); border: 1px solid var(--map-line);
  border-radius: var(--radius-lg); box-shadow: inset 0 1px 0 rgb(255 255 255 / 0.08);
  --border: rgb(255 255 255 / 0.2); --background: rgb(255 255 255 / 0.06);
}
.card { padding: 1.75rem; }
.card h2 { margin: 0 0 var(--space-3); }
.card :slotted(p.muted) { margin: var(--space-3) 0 0; }
.card :slotted(p.muted + p.muted) { margin-top: var(--space-1); }

@media (max-width: 48rem) {
  .grid { grid-template-columns: minmax(0, 1fr); align-items: start; padding: var(--space-4) var(--space-3) 16rem; }
  .brand-big { margin-bottom: var(--space-3); }
}
@media (prefers-reduced-motion: reduce) {
  .tw, .swell-aura, .swell-shimmer, .crest-dot, .mote { animation: none; }
}
</style>
