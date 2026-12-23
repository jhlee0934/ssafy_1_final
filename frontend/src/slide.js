// 고르기 단추 묶음(.seg)과 머리 띠 메뉴의 고른 표시를 미끄러뜨린다: 고른 단추의 자리를 재어 CSS 변수로 넘기고, 그리기는 styles.css가 한다.
// 감춰져 있어(v-show, 닫힌 서랍) 폭이 0이면 표시를 걷는다. 다시 보일 때 0에서 늘어나지 않고 제자리에 바로 나타난다
function place(el) {
  const on = el.querySelector(':scope > :is([aria-pressed="true"], .on)')
  if (!on?.offsetWidth) return el.removeAttribute('data-slide')
  for (const [k, v] of [['--sx', on.offsetLeft], ['--sy', on.offsetTop], ['--sw', on.offsetWidth], ['--sh', on.offsetHeight]]) el.style.setProperty(k, `${v}px`)
  el.setAttribute('data-slide', '')
}

const observers = new WeakMap()
export const vSlide = {
  mounted(el) {
    place(el)
    // 글꼴이 늦게 오거나 서랍이 열려 폭이 바뀌면 다시 잰다
    const o = new ResizeObserver(() => place(el))
    o.observe(el)
    observers.set(el, o)
  },
  updated: place,
  beforeUnmount(el) {
    observers.get(el)?.disconnect()
  },
}
