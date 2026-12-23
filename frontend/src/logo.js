// 종목 로고(명세서 4.3 GET /logos). 없는 로고는 404다. 심볼에 $가 든 우선주가 있어 이스케이프한다
// v: 브라우저가 로고를(없다는 응답까지) 하루 기억하므로, 로고 그림을 다시 만들면 숫자를 올려 새로 받게 한다
const LOGO_VERSION = 5
export const logoUrl = (market, symbol) => `/api/logos/${market}/${encodeURIComponent(symbol)}?v=${LOGO_VERSION}`
// 종목 지도용: 밝은 별빛 위라 검은 부분을 밝게 바꾸지 않은 원래 색 로고
export const cutLogoUrl = (market, symbol) => `${logoUrl(market, symbol)}&cut=1`

// 로고 오른쪽 아래에 겹치는 시장 국기. 작은 크기에서도 선명하게 로고 파일에 합치지 않고 화면에서 겹친다
export const flagUrl = (market) => `/flags/${market}.svg`

// 국기의 자리와 크기(로고 왼쪽 위 기준). 로고를 덜 가리게 모서리 밖으로 조금 내보낸다
export function flagBox(size) {
  const w = Math.max(11, Math.round(size * 0.45))
  const h = Math.round(w * 54 / 78)
  return { x: size - w + 3, y: size - h + 2, w, h }
}

// 종목 지도의 점 가운데에 둘 로고의 지름(px)과 투명도. r은 화면에 보이는 점 반지름(px)이고, 점이 작으면 null
// 둘레에 변동성 단계 색이 남게 점의 빛(반지름의 1.3배)보다 작게 둔다. 고른 종목은 점이 작아도 보인다. 로고 파일이 128px이라 80px까지만 키운다
export function dotLogo(r, chosen = false) {
  const opacity = chosen ? 1 : Math.min(Math.max((r - 10) / 6, 0), 1)
  if (!opacity) return null
  return { size: Math.min(80, Math.max(chosen ? 24 : 0, r * 1.6)), opacity }
}

// 트리맵 칸 가운데에 둘 로고의 자리와 크기. 글자 줄 아래로만 내려 겹치지 않게 하고, 너무 작아지면 두지 않는다(null)
// text: 칸 위쪽 글자 줄이 차지하는 높이(글자가 없는 작은 칸은 0)
export function logoBox(w, h, text = 0) {
  const size = Math.floor(Math.min(56, w * 0.5, h * 0.5, h - text - 8))
  if (size < 16) return null
  return { x: (w - size) / 2, y: Math.max((h - size) / 2, text), size }
}
