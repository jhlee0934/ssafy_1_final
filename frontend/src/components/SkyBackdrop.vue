<script>
import { ref } from 'vue'
import { cloudAlpha, nebulaSpots, skyStars } from '../sky.js'

// 종목 묶음 지도의 하늘(별·성운). 지도·트리맵·빈 칸에서 지도로 넘어가는 덮개가 같은 하늘을 이어 보이게 여기 한 번만 그린다(사용자 요청 2026-12-23)
const STARS = skyStars()
const SPOTS = nebulaSpots()
const NEB_PX = 256
// 성운 조각 그림. 화면을 옮겨도 다시 만들지 않게 파일에 하나만 둔다: 포트폴리오에서 만들어 두면 전환과 지도가 바로 쓴다
const sprites = ref([])
let building = false
// Safari에는 requestIdleCallback이 없다
const idle = window.requestIdleCallback ?? ((fn) => setTimeout(fn, 30))

// 성운: 결 있는 조각 그림 넉 장을 처음 한 번만 캔버스로 만들고(조각당 수십 ms라 쉬는 틈에), 천구 위 고정 자리에 별과 같은 시선으로 붙인다.
// 끌 때마다 바뀌는 것은 그림의 자리·크기뿐이다. 점마다 블러 필터를 거는 방식은 끌기 중 매번 다시 그려 무거웠다
function makeSprite(color, i) {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = NEB_PX
  const ctx = canvas.getContext('2d')
  const img = ctx.createImageData(NEB_PX, NEB_PX)
  const alpha = cloudAlpha(NEB_PX, 41 + i * 7, { dark: i === 3 })
  const [r, g, b] = [1, 3, 5].map((k) => parseInt(color.slice(k, k + 2), 16))
  for (let p = 0; p < alpha.length; p++) img.data.set([r, g, b, alpha[p]], p * 4)
  ctx.putImageData(img, 0, 0)
  return canvas.toDataURL()
}
function buildSprites() {
  if (building) return
  building = true
  const root = getComputedStyle(document.documentElement)
  // 파랑·청록·회청 구름, 마지막은 바탕색 먼지 띠(덮어서 어둡게). 보라는 쓰지 않는다(명세서 5.5)
  const colors = ['--map-neb-1', '--map-neb-2', '--map-neb-3', '--surface'].map((n) => root.getPropertyValue(n).trim())
  const made = []
  const next = () => {
    made.push(makeSprite(colors[made.length], made.length))
    // 한 장씩 보이면 구름이 툭툭 생겨나므로 다 만든 뒤 한꺼번에 서서히 띄운다
    if (made.length < colors.length) idle(next)
    else sprites.value = made
  }
  idle(next)
}
</script>

<script setup>
import { computed, useId } from 'vue'

// svg 안에 넣는 <g>다. lens는 sky.js의 makeLens·skyLens 결과(dir만 쓴다)
const props = defineProps({
  lens: { type: Object, required: true },
  w: { type: Number, required: true },
  h: { type: Number, required: true },
})
buildSprites()
// 그림을 기다린 첫 화면에서만 성운을 서서히 띄운다. 이미 있으면 바로 그린다: 전환 덮개가 이어받을 때 성운이 꺼졌다 켜지지 않게
const late = !sprites.value.length
const vignette = useId()

const stars = computed(() => STARS.flatMap((s, id) => {
  const p = props.lens.dir(s.d)
  return p && p.x > -2 && p.x < props.w + 2 && p.y > -2 && p.y < props.h + 2 ? [{ ...s, id, x: p.x, y: p.y }] : []
}))
// 반짝이지 않는 별(다섯에 넷)은 밝기 네 단계로 묶어 path 넷으로 그린다. 별마다 원을 두면 끌 때마다 원 수백 개를 고치고 그려
// 끌기가 develop보다 무거웠다(MR !123 리뷰). 반짝이는 별은 저마다 애니메이션 박자가 달라 원으로 남긴다
const STAR_STEPS = 4
const starLayers = computed(() => {
  const paths = Array.from({ length: STAR_STEPS }, () => [])
  const twinkle = []
  for (const s of stars.value) {
    if (s.tw) twinkle.push(s)
    // 밝기 0.25~0.9(skyStars)를 네 칸으로
    else paths[Math.min(STAR_STEPS - 1, Math.floor(((s.o - 0.25) / 0.65) * STAR_STEPS))].push(`M${s.x - s.r} ${s.y}a${s.r} ${s.r} 0 1 0 ${2 * s.r} 0a${s.r} ${s.r} 0 1 0 ${-2 * s.r} 0`)
  }
  return { paths: paths.map((d, i) => ({ d: d.join(''), o: 0.25 + (0.65 * (i + 0.5)) / STAR_STEPS })), twinkle }
})
const nebula = computed(() => SPOTS.flatMap((n, id) => {
  const href = sprites.value[n.sprite]
  const p = href && props.lens.dir(n.d)
  if (!p) return []
  const w = 2 * n.size * p.s
  return p.x + w < 0 || p.x - w > props.w || p.y + w < 0 || p.y - w > props.h ? [] : [{ ...n, id, href, x: p.x, y: p.y, w }]
}))
</script>

<template>
  <g class="sky-backdrop" aria-hidden="true">
    <defs>
      <!-- 판 가장자리를 바탕색으로 덮어 오목한 면의 테두리처럼 보이게 한다(성운·별 위) -->
      <radialGradient :id="vignette" cx="50%" cy="50%" r="72%">
        <stop offset="0.55" class="edge" stop-opacity="0" />
        <stop offset="1" class="edge" stop-opacity="0.75" />
      </radialGradient>
    </defs>
    <g v-if="nebula.length" class="nebula" :class="{ late }">
      <image v-for="n in nebula" :key="n.id" :href="n.href" :x="n.x - n.w / 2" :y="n.y - n.w / 2" :width="n.w" :height="n.w" :opacity="n.opacity"
             :transform="`rotate(${n.turn} ${n.x} ${n.y})`" preserveAspectRatio="none" />
    </g>
    <path v-for="(p, i) in starLayers.paths" :key="`sp-${i}`" :d="p.d" class="star" :opacity="p.o" />
    <circle v-for="s in starLayers.twinkle" :key="s.id" :cx="s.x" :cy="s.y" :r="s.r" :fill-opacity="s.o" class="star tw" :style="s.tw" />
    <rect :width="w" :height="h" :fill="`url(#${vignette})`" />
  </g>
</template>

<style scoped>
.sky-backdrop { pointer-events: none; }
.star { fill: var(--map-star); }
@keyframes drift-in { from { opacity: 0; } }
.late { animation: drift-in 1200ms ease-out; }
.edge { stop-color: var(--surface); }
/* 끝없이 도는 애니메이션에는 opacity를 쓰지 않는다(ClusterZoomMap의 주석: 합성 레이어) */
@keyframes tw { 0%, 100% { fill-opacity: 0.15; } 50% { fill-opacity: 0.95; } }
.tw { animation: tw 5s ease-in-out infinite; }
@media (prefers-reduced-motion: reduce) { .tw, .late { animation: none; } }
</style>
