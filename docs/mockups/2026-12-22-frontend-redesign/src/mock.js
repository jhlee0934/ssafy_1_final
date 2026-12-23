// 파고 프런트 개편 시안의 공통 스크립트: 시안 조작 띠, 3탭 머리 띠, 알림 서랍, 별·성운 배경, 간단한 선 차트.
// 시안용이라 본 코드(frontend/src)의 스토어·API는 쓰지 않고 예시 값만 그린다
(function () {
  // 선 아이콘. frontend/src/components/Icon.vue와 같은 24px 선 모양(Lucide)이고, 종(bell)·넓히기·좁히기·뒤로는 시안에서 새로 더했다
  const ICONS = {
    bell: ['M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9', 'M10.3 21a1.94 1.94 0 0 0 3.4 0'],
    close: ['M18 6 6 18', 'M6 6l12 12'],
    back: ['M15 18l-6-6 6-6'],
    widen: ['M15 3h6v6', 'M9 21H3v-6', 'M21 3l-7 7', 'M3 21l7-7'],
    narrow: ['M4 14h6v6', 'M20 10h-6V4', 'M14 10l7-7', 'M3 21l7-7'],
    upload: ['M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4', 'M17 8 12 3 7 8', 'M12 3v12'],
    download: ['M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4', 'M7 10l5 5 5-5', 'M12 15V3'],
    edit: ['M12 20h9', 'M16.4 3.6a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z'],
    save: ['M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z', 'M17 21v-7a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v7', 'M7 3v4a1 1 0 0 0 1 1h7'],
    plus: ['M5 12h14', 'M12 5v14'],
    undo: ['M9 14 4 9l5-5', 'M4 9h10.5a5.5 5.5 0 0 1 0 11H11'],
    alert: ['M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z', 'M12 8v4', 'M12 16h.01'],
    star: ['M12 3l2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9z'],
  }
  function icon(name, size = 18, fill = 'none') {
    return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="${fill}" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${ICONS[name].map((d) => `<path d="${d}"/>`).join('')}</svg>`
  }
  // frontend/src/assets/pago-mark.svg 그대로(물결 아래 세로선이 파도의 높이를 잰다)
  const mark = (size = 28) => `<svg width="${size}" height="${size}" viewBox="0 0 64 64" aria-hidden="true"><rect width="64" height="64" rx="15" fill="#1f4a96"/><path d="M25 31V44" fill="none" stroke="#93b3e6" stroke-width="3.5" stroke-linecap="round"/><path d="M9 44C15 44 18 21 25 21C32 21 34 44 40 44C45 44 47 33 55 33" fill="none" stroke="#ffffff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/></svg>`

  // 예시 알림. 문장 틀은 frontend/src/copy.js의 alertText와 같다
  const ALERTS = [
    { type: 'urgent', title: '확인이 필요한 변화', pf: '기본 포트폴리오', time: '12분 전', unread: true, text: '주식 비율 68.0%가 이번 기준 57.6%에서 10%p 넘게 벗어났습니다' },
    { type: 'surge', title: '가격 급변', time: '34분 전', unread: true, text: 'SK하이닉스 171,200원(−6.2%) · 평소 하루 변동의 2.8배' },
    { type: 'disclosure', title: '새 공시', time: '오늘', unread: true, text: 'NAVER · 주요사항보고서(자기주식취득결정)' },
    { type: 'sentiment', title: '시장 심리 전환', pf: '기본 포트폴리오', time: '어제', text: '시장 심리가 공포 구간(31)에 들어섰습니다. 이번 기준 주식 비율이 61.0% → 57.6%가 되어, 1,653,000원을 현금으로 둘 몫이 생겼습니다.' },
    { type: 'checkup', title: '점검일', pf: '기본 포트폴리오', time: '12월 19일', text: '오늘 점검에서 조정할 것이 있습니다: 자산 비율이 허용 폭을 벗어남, 묶음 집중 한도 초과' },
    { type: 'stoploss', title: '손절선', time: '12월 18일', text: '현대차 208,500원 · 손절선 210,000원 아래로 내려왔습니다' },
    { type: 'disclosure', title: '새 공시', time: '12월 17일', text: '삼성전자 · 현금ㆍ현물배당결정' },
    { type: 'surge', title: '가격 급변', time: '12월 16일', text: 'NVIDIA $148.20(+5.4%) · 평소 하루 변동의 2.1배' },
  ]
  const ALERT_TABS = [
    { key: 'all', label: '전체', types: null },
    { key: 'pf', label: '점검·변화', types: ['checkup', 'urgent', 'sentiment'] },
    { key: 'price', label: '가격', types: ['surge', 'stoploss'] },
    { key: 'disclosure', label: '공시', types: ['disclosure'] },
  ]

  const esc = (s) => String(s).replace(/[&<>"]/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[ch])

  function alertRows(tab) {
    const types = ALERT_TABS.find((t) => t.key === tab).types
    return ALERTS.filter((a) => !types || types.includes(a.type)).map((a) => `
      <li><button type="button" class="alert-row${a.unread ? '' : ' read'}">
        <span class="dot${a.unread ? ' on' : ''}" aria-hidden="true"></span>
        <span class="head">${a.unread ? '<span class="sr-only">읽지 않음</span>' : ''}<strong>${a.title}</strong>${a.pf ? `<span class="chip">${a.pf}</span>` : ''}<time>${a.time}</time></span>
        <span class="text">${esc(a.text)}</span>
      </button></li>`).join('')
  }

  let drawerEl = null
  let scrimEl = null
  let bellEl = null
  let alertTab = 'all'
  const unread = () => ALERTS.filter((a) => a.unread).length

  function paintDrawer() {
    const n = unread()
    drawerEl.innerHTML = `
      <div class="drawer-head">
        <h2 id="drawer-title">알림 <span class="n">읽지 않음 ${n}</span></h2>
        <span class="drawer-tools">
          <button type="button" class="button secondary small" data-act="read-all" ${n ? '' : 'disabled'}>모두 읽음</button>
          <button type="button" class="button secondary small" data-act="close">닫기</button>
        </span>
      </div>
      <div class="seg" role="group" aria-label="알림 종류">
        ${ALERT_TABS.map((t) => `<button type="button" data-tab="${t.key}" aria-pressed="${t.key === alertTab}">${t.label}</button>`).join('')}
      </div>
      <ul class="alert-list">${alertRows(alertTab)}</ul>
      <p class="drawer-foot caption">최근 50건까지 보입니다. 누르면 읽음이 되고 해당 화면으로 갑니다(점검·변화 → 포트폴리오, 가격 → 종목, 공시 → 원문).</p>`
    const badge = bellEl.querySelector('.badge')
    badge.hidden = !n
    badge.firstChild.textContent = n
  }

  function setDrawer(open) {
    drawerEl.hidden = scrimEl.hidden = !open
    bellEl.setAttribute('aria-expanded', String(open))
    if (open) paintDrawer()
  }

  // 시안 상태는 주소의 #으로 둔다(예: stocks.html#detail). '+'로 여러 값을 함께 쓴다(예: #perf+clean)
  const stateParts = () => decodeURIComponent(location.hash.slice(1)).split('+').filter(Boolean)

  function shell({ tab = null, name, states = [], onState = null, header = true }) {
    const bar = document.createElement('div')
    bar.className = 'mockbar'
    bar.innerHTML = `
      ${name.startsWith("파고 프런트") ? "" : `<a href="index.html">시안 목록</a>`}
      <span class="mock-name">${name}</span>
      <nav class="mock-states" aria-label="시안 상태">${states.map((s) => `<a href="#${s.hash}">${s.label}</a>`).join('')}</nav>`

    const frag = document.createDocumentFragment()
    frag.append(bar)
    if (header) {
      const head = document.createElement('header')
      head.className = 'header'
      const link = (key, href, label) => `<a href="${href}"${tab === key ? ' aria-current="page"' : ''}>${label}</a>`
      head.innerHTML = `
        <a href="portfolio.html" class="brand" aria-label="파고 PAGO 첫 화면">${mark()}<span class="ko">파고</span><span class="en" aria-hidden="true">PAGO</span></a>
        <nav class="menu" aria-label="주 메뉴">${link('portfolio', 'portfolio.html', '포트폴리오')}${link('stocks', 'stocks.html', '종목')}${link('news', 'news.html', '뉴스')}</nav>
        <div class="header-right">
          <button type="button" class="bell" aria-label="알림" title="알림" aria-haspopup="dialog" aria-expanded="false">${icon('bell')}<span class="badge">0<span class="sr-only">개 읽지 않음</span></span></button>
          <a href="#" class="account">내 정보</a>
        </div>`
      scrimEl = Object.assign(document.createElement('div'), { className: 'scrim', hidden: true })
      drawerEl = Object.assign(document.createElement('aside'), { className: 'drawer', hidden: true })
      drawerEl.setAttribute('role', 'dialog')
      drawerEl.setAttribute('aria-labelledby', 'drawer-title')
      bellEl = head.querySelector('.bell')
      bellEl.addEventListener('click', () => setDrawer(drawerEl.hidden))
      scrimEl.addEventListener('click', () => setDrawer(false))
      drawerEl.addEventListener('click', (e) => {
        const t = e.target.closest('button')
        if (!t) return
        if (t.dataset.act === 'close') return setDrawer(false)
        if (t.dataset.act === 'read-all') ALERTS.forEach((a) => { a.unread = false })
        if (t.dataset.tab) alertTab = t.dataset.tab
        if (t.classList.contains('alert-row')) {
          const shown = ALERTS.filter((a) => { const ty = ALERT_TABS.find((x) => x.key === alertTab).types; return !ty || ty.includes(a.type) })
          const i = [...drawerEl.querySelectorAll('.alert-row')].indexOf(t)
          if (shown[i]) shown[i].unread = false
        }
        paintDrawer()
      })
      document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !drawerEl.hidden) setDrawer(false) })
      frag.append(head, scrimEl, drawerEl)
    }
    document.body.prepend(frag)
    if (header) paintDrawer()

    const apply = () => {
      const parts = stateParts()
      const now = parts.join('+') || (states[0] && states[0].hash) || ''
      bar.querySelectorAll('.mock-states a').forEach((a) => a.setAttribute('aria-current', String(decodeURIComponent(a.getAttribute('href')) === `#${now}`)))
      if (header) setDrawer(parts.includes('drawer'))
      if (onState) onState(parts.length ? parts : (states[0] ? states[0].hash.split('+') : []))
    }
    window.addEventListener('hashchange', apply)
    apply()
  }

  // 씨앗 고정 난수(ClusterZoomMap.vue의 seeded와 같다): 새로고침해도 별·점이 같은 자리에 있다
  function seeded(seed) {
    return () => {
      seed = (seed + 0x6d2b79f5) | 0
      let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296
    }
  }

  // 별과 성운(ClusterZoomMap.vue): 별 수는 판 크기에 비례, 다섯에 하나만 반짝인다. 성운은 파랑·초록 방사형 면 둘
  function sky(w, h, id = 'sky') {
    const rnd = seeded(7)
    const n = Math.round(Math.min(260, (w * h) / 3600))
    let stars = ''
    for (let i = 0; i < n; i++) {
      const r = [0.5, 0.6, 0.7, 0.9, 1.1, 1.4][Math.floor(rnd() * 6)]
      const x = rnd() * w
      const y = rnd() * h
      const o = 0.25 + rnd() * 0.65
      const tw = i % 5 === 0 ? ` class="tw" style="animation-delay:-${(rnd() * 6).toFixed(1)}s;animation-duration:${(3 + rnd() * 4).toFixed(1)}s"` : ''
      stars += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r}" fill="#dfe8ff" opacity="${o.toFixed(2)}"${tw}/>`
    }
    return `<defs>
        <radialGradient id="${id}-neb-0" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#2f5fb3" stop-opacity="0.22"/><stop offset="1" stop-color="#2f5fb3" stop-opacity="0"/></radialGradient>
        <radialGradient id="${id}-neb-1" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#32856c" stop-opacity="0.12"/><stop offset="1" stop-color="#32856c" stop-opacity="0"/></radialGradient>
      </defs>
      <ellipse cx="${w * 0.42}" cy="${h * 0.45}" rx="${w * 0.38}" ry="${h * 0.42}" fill="url(#${id}-neb-0)"/>
      <ellipse cx="${w * 0.7}" cy="${h * 0.75}" rx="${w * 0.3}" ry="${h * 0.3}" fill="url(#${id}-neb-1)"/>
      <g>${stars}</g>`
  }

  // 예시 시계열(난수 걸음). 씨앗이 같으면 늘 같은 선이다
  function walk(seed, n, start, drift, vol) {
    const rnd = seeded(seed)
    const out = [start]
    for (let i = 1; i < n; i++) out.push(out[i - 1] * (1 + drift + (rnd() - 0.5) * 2 * vol))
    return out
  }

  // 간단한 선 차트. 칸의 실제 폭(px)으로 그려 글자가 눌리지 않는다. fan: 마지막 값에서 한 달 뒤 범위로 벌어지는 부채꼴
  function lineChart(el, { series, xLabels = [], height = 220, yFormat = String, fan = null, label = '' }) {
    const w = Math.max(el.clientWidth, 220)
    const h = height
    const pad = { l: 2, r: 62, t: 8, b: 22 }
    const all = series.flatMap((s) => s.values).concat(fan ? [fan.lo, fan.hi] : [])
    let lo = Math.min(...all)
    let hi = Math.max(...all)
    const m = (hi - lo) * 0.08
    lo -= m
    hi += m
    const n = series[0].values.length
    const plotW = (w - pad.l - pad.r) * (fan ? 0.9 : 1)
    const X = (i) => pad.l + (plotW * i) / (n - 1)
    const Y = (v) => pad.t + (h - pad.t - pad.b) * (1 - (v - lo) / (hi - lo))
    let s = ''
    for (let i = 0; i < 4; i++) {
      const v = lo + ((hi - lo) * (i + 0.5)) / 4
      s += `<line x1="${pad.l}" x2="${w - pad.r}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" stroke="var(--border)" stroke-width="1"/>`
      s += `<text x="${w - pad.r + 6}" y="${(Y(v) + 4).toFixed(1)}">${yFormat(v)}</text>`
    }
    xLabels.forEach((t, i) => {
      const x = pad.l + (plotW * i) / Math.max(xLabels.length - 1, 1)
      s += `<text x="${x.toFixed(1)}" y="${h - 5}" text-anchor="${i === 0 ? 'start' : i === xLabels.length - 1 ? 'end' : 'middle'}">${t}</text>`
    })
    if (fan) {
      const lastX = X(n - 1)
      const lastY = Y(series[0].values[n - 1])
      const endX = w - pad.r
      s += `<polygon points="${lastX},${lastY} ${endX},${Y(fan.hi)} ${endX},${Y(fan.lo)}" fill="var(--accent)" opacity="0.18"/>`
    }
    for (const sr of series) {
      const d = sr.values.map((v, i) => `${i ? 'L' : 'M'}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`).join('')
      s += `<path d="${d}" fill="none" stroke="${sr.color}" stroke-width="${sr.dash ? 1.5 : 2}"${sr.dash ? ' stroke-dasharray="4 4"' : ''} stroke-linejoin="round"/>`
    }
    el.innerHTML = `<svg class="chart" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(label)}">${s}</svg>`
  }

  window.Mock = { shell, icon, mark, seeded, sky, walk, lineChart, esc, stateParts }
})()
