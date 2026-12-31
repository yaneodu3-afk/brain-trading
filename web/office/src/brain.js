// 실제 초파리 뇌. Janelia 의 Male CNS v1.0(https://male-cns.janelia.org, CC BY 4.0)에서 잰 그대로다.
// 선은 신경 536개의 실제 가지 모양, 점은 뇌 신경의 세포체 자리, 겉모양은 뇌 구역 90곳의 모델이다. 가지는 가볍게 솎았고 자리는 옮기지 않았다.
// 밝기는 앱이 준 이 직원 신경망의 계산값이다. 어느 신경에 보여 줄지는 앱이 정했다: 입력은 시각 투사 신경 20종, 중간 세포 여덟은 케니언 세포 여덟 무리, 의견은 버섯체 출력 신경.
import * as THREE from '../vendor/three.module.js';

const url = (name) => new URL(`../brain/${name}`, import.meta.url);
const get = async (name) => { const r = await fetch(url(name)); if (!r.ok) throw new Error(name); return r.arrayBuffer(); };
const place = (q) => { const p = new Float32Array(q.length); for (let i = 0; i < q.length; i++) p[i] = (q[i] / 65535) * 2.1 - 1.05; return p; };
const SLOTS = 20;
export const PARTS = { input: SLOTS, relay: 8 };

let ready;
export function loadBrain() {
  ready ??= Promise.all([get('neurons.bin'), get('surface.bin'), get('branches.bin')]).then(([a, b, c]) => {
    const head = (x) => [new DataView(x).getUint32(4, true), new DataView(x).getUint32(8, true)];
    const [n] = head(a), [v, f] = head(b), [m, shown] = head(c);
    const dots = { at: place(new Uint16Array(a, 12, n * 3)), kind: new Uint8Array(a, 12 + n * 6, n), slot: new Uint8Array(a, 12 + n * 7, n) };
    const skin = new THREE.BufferGeometry();
    skin.setAttribute('position', new THREE.BufferAttribute(place(new Uint16Array(b, 12, v * 3)), 3));
    skin.setIndex(new THREE.BufferAttribute(new Uint32Array(b, 12 + v * 6 + (v % 2 ? 2 : 0), f * 3), 1));
    skin.computeVertexNormals();
    const k = m * 2;
    const twigs = { at: place(new Uint16Array(c, 12, k * 3)), far: new Uint16Array(c, 12 + k * 6, k), kind: new Uint8Array(c, 12 + k * 8, k), slot: new Uint8Array(c, 12 + k * 9, k) };
    // 방에서는 여러 뇌를 함께 그리므로 신경을 넷에 하나만 쓴다. 세포체에서 시작하는 선이 새 신경의 처음이다.
    const few = [];
    for (let i = 0, id = -1, was = false; i < m; i++) { const root = twigs.far[i * 2] === 0; if (root && !was) id++; was = root; if (id % 4 === 0) few.push(i * 2, i * 2 + 1); }
    return { n, shown, segments: m, dots, twigs, few: new THREE.BufferAttribute(new Uint32Array(few), 1), skin, all: geometry(dots), tree: geometry(twigs) };
  });
  return ready;
}
function geometry({ at, kind, slot, far }) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(at, 3));
  g.setAttribute('kind', new THREE.BufferAttribute(kind, 1));
  g.setAttribute('slot', new THREE.BufferAttribute(slot, 1));
  if (far) g.setAttribute('far', new THREE.BufferAttribute(far, 1, true));
  return g;
}

const LEVEL = /* glsl */`
  attribute float kind; attribute float slot;
  uniform float uIn[${SLOTS}]; uniform float uMid[8]; uniform float uOut; uniform float uCount; uniform float uTime; uniform float uFaint;
  float level() {
    float l = 0.0;
    if (slot < ${SLOTS}.0) { int s = int(floor(slot * uCount / ${SLOTS}.0 + 0.001)); for (int i = 0; i < ${SLOTS}; i++) if (i == s) l = uIn[i]; }
    else if (kind > 2.5 && kind < 10.5) { int s = int(kind - 2.5); for (int i = 0; i < 8; i++) if (i == s) l = uMid[i]; }
    else if (kind > 10.5 && kind < 11.5) l = abs(uOut);
    return l;
  }
  vec3 rest() { return kind < 0.5 ? vec3(0.22, 0.46, 0.85) : kind < 1.5 ? vec3(0.20, 0.62, 0.70) : kind < 2.5 ? vec3(0.36, 0.42, 0.88) : kind < 10.5 ? vec3(0.62, 0.44, 0.95) : kind < 12.5 ? vec3(0.85, 0.48, 0.70) : vec3(0.40, 0.70, 0.62); }
  vec3 hot() { return kind > 10.5 ? (uOut >= 0.0 ? vec3(0.33, 1.0, 0.82) : vec3(1.0, 0.46, 0.56)) : kind > 2.5 ? vec3(1.0, 0.62, 0.95) : vec3(1.0, 0.80, 0.36); }`;

// 한 사람의 뇌. lite 는 방 안의 작은 뇌, 아니면 창에서 크게 보는 뇌.
export class Brain {
  constructor(data, { lite = false } = {}) {
    this.group = new THREE.Group();
    this.uniforms = { uIn: { value: new Float32Array(SLOTS) }, uMid: { value: new Float32Array(8) }, uOut: { value: 0 }, uCount: { value: 1 }, uTime: { value: 0 }, uPixel: { value: 1 }, uFaint: { value: lite ? 0.22 : 0.06 } };
    this.target = { in: new Float32Array(SLOTS), mid: new Float32Array(8), out: 0 };
    const glow = { uniforms: this.uniforms, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending };
    this.own = [];
    if (!lite) {
      const dots = new THREE.Points(data.all, new THREE.ShaderMaterial({ ...glow,
        vertexShader: `varying vec4 vC; uniform float uPixel; ${LEVEL}
          void main() { float l = level(); vec4 mv = modelViewMatrix * vec4(position, 1.0); gl_Position = projectionMatrix * mv;
            float px = uPixel * (0.0042 + 0.004 * l) * projectionMatrix[1][1] / -mv.z; gl_PointSize = clamp(px, 1.0, 9.0);
            vC = vec4(mix(rest(), hot(), l), min(1.0, px * px) * (0.07 + 0.35 * l)); }`,
        fragmentShader: 'varying vec4 vC; void main() { float d = length(gl_PointCoord - 0.5); if (d > 0.5) discard; gl_FragColor = vec4(vC.rgb, vC.a * smoothstep(0.5, 0.1, d)); }' }));
      this.own.push(dots);
    }
    let tree = data.tree;
    if (lite) { tree = new THREE.BufferGeometry(); for (const [k, v] of Object.entries(data.tree.attributes)) tree.setAttribute(k, v); tree.setIndex(data.few); }
    // 빛은 세포체에서 가지 끝으로 흐른다.
    this.own.push(new THREE.LineSegments(tree, new THREE.ShaderMaterial({ ...glow,
      vertexShader: `attribute float far; varying vec4 vC; ${LEVEL}
        void main() { float l = level(); float wave = 0.45 + 0.55 * pow(0.5 + 0.5 * sin(far * 46.0 - uTime * 4.0 + slot + kind), 3.0);
          vC = vec4(mix(rest(), hot(), min(1.0, l * 1.5)), uFaint + l * wave * 0.5); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
      fragmentShader: 'varying vec4 vC; void main() { gl_FragColor = vC; }' })));
    this.own.push(new THREE.Mesh(data.skin, new THREE.ShaderMaterial({ transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending,
      vertexShader: 'varying vec3 vN; varying vec3 vE; void main() { vec4 mv = modelViewMatrix * vec4(position, 1.0); vN = normalize(normalMatrix * normal); vE = normalize(-mv.xyz); gl_Position = projectionMatrix * mv; }',
      fragmentShader: `varying vec3 vN; varying vec3 vE; void main() { float r = pow(1.0 - abs(dot(normalize(vN), normalize(vE))), 2.0); gl_FragColor = vec4(vec3(0.36, 0.60, 1.0), r * ${lite ? '0.14' : '0.10'}); }` })));
    for (const o of this.own) o.frustumCulled = false;
    this.group.add(...this.own);
  }

  // activity 는 앱이 준 0~1 값, sign 은 의견의 방향이다.
  set(circuit, activity = {}, sign = 1) {
    const inputs = circuit.nodes.filter((n) => n.kind === 'input'), relays = circuit.nodes.filter((n) => n.kind === 'relay'), out = circuit.nodes.find((n) => n.kind === 'output');
    const v = (n) => Math.min(1, Math.max(0, Number(activity?.[n?.id]) || 0));
    this.uniforms.uCount.value = Math.max(1, Math.min(PARTS.input, inputs.length));
    for (let i = 0; i < PARTS.input; i++) this.target.in[i] = v(inputs[i]);
    for (let i = 0; i < PARTS.relay; i++) this.target.mid[i] = v(relays[i]);
    this.target.out = v(out) * (sign < 0 ? -1 : 1);
  }

  tick(dt, now, pixels) {
    const u = this.uniforms, k = 1 - Math.exp(-6 * dt);
    for (let i = 0; i < PARTS.input; i++) u.uIn.value[i] += (this.target.in[i] - u.uIn.value[i]) * k;
    for (let i = 0; i < PARTS.relay; i++) u.uMid.value[i] += (this.target.mid[i] - u.uMid.value[i]) * k;
    u.uOut.value += (this.target.out - u.uOut.value) * k;
    u.uTime.value = now / 1000; u.uPixel.value = pixels;
  }

  // 모양은 여럿이 함께 쓰므로 재질만 치운다.
  dispose() { for (const o of this.own) o.material.dispose(); }
}

// 창 안에서 크게 돌려 보는 뇌.
export async function mountBrain(host, circuit) {
  const data = await loadBrain();
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  host.append(renderer.domElement);
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(34, 1, 0.05, 30), brain = new Brain(data), calm = matchMedia('(prefers-reduced-motion: reduce)');
  scene.add(brain.group);
  let yaw = 0.3, pitch = 0.1, far = 2.9, drag = null, last = performance.now(), idle = 0;
  const el = renderer.domElement, stop = new AbortController(), o = { signal: stop.signal };
  el.addEventListener('pointerdown', (e) => { drag = [e.clientX, e.clientY]; el.setPointerCapture(e.pointerId); }, o);
  el.addEventListener('pointermove', (e) => { if (!drag) return; yaw += (e.clientX - drag[0]) * 0.008; pitch = Math.max(-1.4, Math.min(1.4, pitch + (e.clientY - drag[1]) * 0.008)); drag = [e.clientX, e.clientY]; idle = -4; }, o);
  for (const n of ['pointerup', 'pointercancel']) el.addEventListener(n, () => { drag = null; }, o);
  el.addEventListener('wheel', (e) => { e.preventDefault(); far = Math.max(1.2, Math.min(6, far * Math.exp(e.deltaY * 0.001))); idle = -4; }, { ...o, passive: false });
  const fit = () => { const w = host.clientWidth, h = host.clientHeight; if (!w || !h) return; renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix(); };
  const ro = new ResizeObserver(fit); ro.observe(host); fit();
  renderer.setAnimationLoop((t) => {
    const dt = Math.min(0.05, (t - last) / 1000); last = t; idle += dt;
    if (!drag && idle > 0 && !calm.matches) yaw += dt * 0.12;
    brain.group.rotation.set(pitch, yaw, 0, 'XYZ');
    camera.position.z = far * Math.max(1, 1.45 / camera.aspect);
    brain.tick(dt, calm.matches ? 0 : t, renderer.getPixelRatio() * host.clientHeight);
    renderer.render(scene, camera);
  });
  return { brain, neurons: data.n, shapes: data.shown, set: (c, a, s) => brain.set(c, a, s), destroy() { renderer.setAnimationLoop(null); stop.abort(); ro.disconnect(); brain.dispose(); renderer.dispose(); el.remove(); } };
}
