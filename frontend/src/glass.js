// 트리맵 칸의 유리(사용자 요청 2026-12-23: iOS 리퀴드 글래스). 유리로 보이게 하는 것은 테두리 선이 아니라 굴절이다: 가장자리가 볼록하게 말린 유리판을
// 가정하고, 픽셀마다 표면 기울기에서 꺾인 시선(스넬 법칙)이 닿는 자리의 빛을 읽는다. SVG·CSS로는 굴절을 모든 브라우저에서 그릴 수 없어 WebGL을 쓴다

// 빛의 세기(유리 바탕에 섞이는 등급 색의 비율): 한가운데 0.88에서 멀어지며 0.29로. 끝을 0에 가깝게 두면 빛이 닿지 않는 곳이 검게 탁해진다
export const PEAK = 0.88
const FLOOR = 0.29
export const glow = (t) => Math.exp(-((t / 0.48) ** 1.7))
// 글자 뒤 짙은 유리의 농도와 거기 섞는 등급 색. 흰 글자 대비 4.5:1이 남는 값이다(style-rules.test.js)
export const SHADE = 0.66
export const SHADE_TINT = 0.24
// 불빛 알맹이가 비친 자리의 흰빛 비율과 섞는 정도
export const HOT = 0.55
export const MAX_LIGHTS = 4

const VERT = `
attribute vec2 at; uniform vec2 uRes; uniform vec4 uBox; varying vec2 p;
void main() { p = uBox.xy + at * uBox.zw; vec2 c = p / uRes * 2. - 1.; gl_Position = vec4(c.x, -c.y, 0., 1.); }`

const FRAG = `
precision highp float;
varying vec2 p;
uniform vec4 uBox;       // 칸의 자리·크기(px)
uniform float uDpr, uR, uPass, uShade, uDeep;
uniform vec3 uTile, uGlass, uKey;
uniform sampler2D uBack;  // 집어 든 유리 밑에 깔린 판
uniform float uThru;      // 뒤 화면이 비치는 정도(0~1)
uniform vec4 uSee;       // 판에서 이 그림의 자리(x, y)와 판의 크기. 크기가 0이면 비추지 않는다
uniform vec4 uL[${MAX_LIGHTS}];    // 빛: x, y, 반지름, 안 씀. 첫째가 이 칸의 빛이다
uniform vec3 uN[${MAX_LIGHTS}];    // 이웃 빛: 스미는 세기, 칸까지의 거리, 유리 뒤로 넘어온 정도

float glow(float t) { return exp(-pow(t / .48, 1.7)); }
// 둥근 네모까지의 거리(안쪽이 음수)와 바깥 방향
float edge(vec2 q, vec2 h, float r, out vec2 n) {
  vec2 a = abs(q) - (h - r), s = vec2(q.x < 0. ? -1. : 1., q.y < 0. ? -1. : 1.);
  vec2 m = max(a, 0.);
  n = (a.x > 0. && a.y > 0.) ? normalize(m) * s : (a.x > a.y ? vec2(s.x, 0.) : vec2(0., s.y));
  return length(m) + min(max(a.x, a.y), 0.) - r;
}
// q 자리로 새어 오는 빛의 양
float light(vec2 q) {
  float own = (${FLOOR} + ${(PEAK - FLOOR).toFixed(2)} * glow(distance(q, uL[0].xy) / uL[0].z)) * uPass;
  for (int i = 1; i < ${MAX_LIGHTS}; i++) {
    if (uL[i].z <= 0.) continue;
    float d = distance(q, uL[i].xy);
    float soft = uN[i].x * pow(1. - clamp((d - uN[i].y) / uDeep, 0., 1.), 2.4);
    own += (1. - own) * mix(soft, ${PEAK} * uPass * glow(d / uL[i].z), uN[i].z);
  }
  return own;
}
// 불빛의 알맹이. 유리를 지나며 뿌옇게 번진 밝은 점으로 비친다
float core(vec2 q) {
  float c = 0.;
  for (int i = 0; i < ${MAX_LIGHTS}; i++) {
    if (uL[i].z <= 0.) continue;
    float d = distance(q, uL[i].xy) / clamp(uL[i].z * .1, 9., 46.);
    c += (i == 0 ? 1. : uN[i].z) * exp(-d * d);
  }
  return min(c, 1.) * uPass;
}
// 밑의 판을 조금 뿌옇게 읽는다
vec4 back(vec2 q) {
  vec4 sum = vec4(0.);
  for (int i = 0; i < 12; i++) {
    float a = float(i) * 2.4, r = 2.2 * sqrt(float(i));
    vec2 uv = (q + uSee.xy + vec2(cos(a), sin(a)) * r) / uSee.zw;
    if (uv.x > 0. && uv.y > 0. && uv.x < 1. && uv.y < 1.) sum += texture2D(uBack, uv);
  }
  return sum / 12.;
}
void main() {
  vec2 h = uBox.zw * .5, q = p - uBox.xy - h, n;
  float cut = edge(q, h, uR, n);
  float cover = clamp(.5 - cut * uDpr, 0., 1.);
  if (cover <= 0.) discard;
  float low = min(uBox.z, uBox.w);
  // 말린 테두리의 폭. 이보다 둥근 네모로 거리를 재야 모서리에서 기울기가 부드럽게 돌아 액자처럼 꺾인 금이 생기지 않는다
  float rim = clamp(low * .16, 4., 24.);
  float d = edge(q, h, min(rim * 1.5, low * .5), n);
  float t = clamp(-d / rim, 0., 1.);
  // 볼록한 단면(사분원보다 완만한 초타원)의 기울기 → 굴절각 → 두께만큼 밀린 자리
  float slope = pow(1. - t, 2.) * 3.2;
  float tilt = atan(slope);
  float bend = tan(tilt - asin(sin(tilt) / 1.5)) * min(low * .9, 190.);
  // 파장마다 꺾이는 정도가 달라 가장자리에 옅은 색 번짐이 생긴다
  vec3 lit = vec3(light(p - n * bend * .9), light(p - n * bend), light(p - n * bend * 1.12));
  // 볼록한 가장자리는 빛을 모은다
  lit = min(lit * (1. + .5 * (1. - t) * (1. - t)), vec3(1.));
  vec3 color = mix(uGlass, uTile, lit);
  float hot = core(p - n * bend);
  color = mix(color, mix(uTile, vec3(1.), ${HOT}), hot * ${HOT});
  float alpha = 1.;
  if (uSee.z > 0.) {
    // 색유리라 비친 색이 제 색 쪽으로 물든다
    vec4 r = back(p - n * bend * .55 * .9), g = back(p - n * bend * .55), b = back(p - n * bend * .55 * 1.12);
    vec3 under = vec3(r.r, g.g, b.b);
    // 가운데와 가장자리가 비슷한 만큼 비쳐야 한다. 가장자리만 진하면 어두운 판에 밝은 액자를 두른 것처럼 보인다
    // 가운데는 비워 두어 뒤 화면이 그대로 비치고(뿌옇게 하는 것은 HoldingsTreemap의 .fly-pane 스타일), 휘는 가장자리만 직접 그린다
    float bent = 1. - t;
    color = mix(color, under * mix(vec3(1.), uTile * 1.5, .35) + color * .12, .5 * g.a * smoothstep(0., .6, bent) * uThru);
    alpha = 1. - .45 * uThru * (1. - smoothstep(0., .8, bent));
  }
  color *= alpha;
  // 글자 뒤 짙은 유리. 가장자리(글자가 없는 곳)에서는 옅게 해 굴절이 끊기지 않게 하되, 좁은 칸은 글자가 가장자리까지 차서 그대로 둔다
  if (uShade > 0.) {
    float y = p.y - uBox.y;
    float s = ${SHADE} * (1. - smoothstep(54., uShade, y)) * mix(low < 60. ? 1. : .72, 1., smoothstep(2., 11., -cut));
    color = mix(color, mix(uGlass, uTile, ${SHADE_TINT} * uPass), s);
    alpha = mix(alpha, 1., s);
  }
  // 표면 반사: 기운 면일수록 많이 비치고(프레넬), 두 광원을 향한 쪽에서 맺힌다. 면 안쪽에 맺히는 넓은 반사는 옛 젤 단추처럼 보여 넣지 않는다
  vec3 N = vec3(n * sin(tilt), cos(tilt));
  float fres = pow(1. - N.z, 2.) * smoothstep(-3.2, -.4, cut);
  float a = dot(n, uKey.xy), b = -a;
  float spec = fres * (.1 + 1.7 * pow(max(a, 0.), 3.5) + 1. * pow(max(b, 0.), 4.));
  spec = clamp(spec, 0., .95);
  color += (1. - color) * spec;
  alpha = mix(alpha, 1., spec);
  // 유리판의 맨 끝 선. 아주 얇게 잡아 옆 칸과 갈라 보인다
  color *= 1. - .35 * smoothstep(-.8, .2, cut);
  // 어두운 색 띠가 지지 않게 반 단계 흩뜨린다
  color += (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - .5) / 255.;
  gl_FragColor = vec4(clamp(color, 0., alpha), alpha) * cover;
}`

function build() {
  const canvas = document.createElement('canvas')
  const gl = canvas.getContext('webgl', { alpha: true, premultipliedAlpha: true, antialias: false })
  if (!gl) return null
  const program = gl.createProgram()
  for (const [type, text] of [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, FRAG]]) {
    const shader = gl.createShader(type)
    gl.shaderSource(shader, text)
    gl.compileShader(shader)
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) { console.error('유리 셰이더', gl.getShaderInfoLog(shader)); return null }
    gl.attachShader(program, shader)
  }
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null
  gl.useProgram(program)
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW)
  const at = gl.getAttribLocation(program, 'at')
  gl.enableVertexAttribArray(at)
  gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 0, 0)
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture())
  for (const [k, v] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, k, v)
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true)
  gl.enable(gl.BLEND)
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA)
  const names = ['uRes', 'uBox', 'uDpr', 'uR', 'uPass', 'uShade', 'uDeep', 'uTile', 'uGlass', 'uKey', 'uL', 'uN', 'uSee', 'uThru']
  return { canvas, gl, at: Object.fromEntries(names.map((n) => [n, gl.getUniformLocation(program, n)])) }
}

// 그리는 도구는 하나만 두고 결과를 화면의 2D 캔버스로 옮긴다. 진단 비교처럼 트리맵이 여럿이거나 칸을 집어 들 때마다 WebGL을 새로 열면 브라우저 한도에 걸린다
let tool
function glassTool() {
  // 그래픽 장치가 끊기면(절전 등) 다음에 그릴 때 새로 연다
  if (tool === undefined || tool?.gl.isContextLost()) tool = build()
  return tool
}
export const hasGlass = () => !!glassTool()

// target(2D 캔버스)에 유리판들을 그린다. pane: { x, y, w, h, r, tile·glass([r, g, b] 0~1), pass(빛 통과율), shade(글자 뒤가 풀리는 높이, 0이면 없음), deep, lights: [{ x, y, r, soft, from, over }] }
// key는 하이라이트를 만드는 빛의 방향(라디안). under: 유리 밑에 비칠 판 { canvas, x, y(판에서 이 그림의 자리), w, h, thru(비치는 정도 0~1) }
export function drawGlass(target, w, h, panes, key, under = null) {
  const t = glassTool()
  if (!t || !target) return
  const { gl, canvas, at } = t
  const dpr = window.devicePixelRatio || 1
  const [pw, ph] = [Math.max(1, Math.round(w * dpr)), Math.max(1, Math.round(h * dpr))]
  if (target.width !== pw || target.height !== ph) Object.assign(target, { width: pw, height: ph })
  // 도구 캔버스는 키우기만 한다: 크기를 바꿀 때마다 메모리를 다시 잡는다
  if (canvas.width < pw || canvas.height < ph) Object.assign(canvas, { width: Math.max(canvas.width, pw), height: Math.max(canvas.height, ph) })
  gl.viewport(0, canvas.height - ph, pw, ph)
  gl.clearColor(0, 0, 0, 0)
  gl.clear(gl.COLOR_BUFFER_BIT)
  gl.uniform2f(at.uRes, w, h)
  gl.uniform1f(at.uDpr, dpr)
  gl.uniform3f(at.uKey, Math.cos(key), Math.sin(key), 0)
  if (under) gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, under.canvas)
  gl.uniform4f(at.uSee, ...(under ? [under.x, under.y, under.w, under.h] : [0, 0, 0, 0]))
  gl.uniform1f(at.uThru, under?.thru ?? 0)
  for (const p of panes) {
    if (!(p.w > 1 && p.h > 1)) continue
    const [L, N] = [new Float32Array(MAX_LIGHTS * 4), new Float32Array(MAX_LIGHTS * 3)]
    p.lights.slice(0, MAX_LIGHTS).forEach((l, i) => { L.set([l.x, l.y, l.r, 0], i * 4); N.set([l.soft ?? 0, l.from ?? 0, l.over ?? 0], i * 3) })
    gl.uniform4f(at.uBox, p.x, p.y, p.w, p.h)
    gl.uniform1f(at.uR, p.r)
    gl.uniform1f(at.uPass, p.pass)
    gl.uniform1f(at.uShade, p.shade)
    gl.uniform1f(at.uDeep, p.deep)
    gl.uniform3fv(at.uTile, p.tile)
    gl.uniform3fv(at.uGlass, p.glass)
    gl.uniform4fv(at.uL, L)
    gl.uniform3fv(at.uN, N)
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4)
  }
  const ctx = target.getContext('2d')
  ctx.clearRect(0, 0, pw, ph)
  // 같은 작업 안에서 바로 옮겨야 한다. WebGL 캔버스는 화면을 그린 뒤 내용이 지워진다
  ctx.drawImage(canvas, 0, 0, pw, ph, 0, 0, pw, ph)
}
