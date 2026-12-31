// 3D 사무실. 앱 데이터를 그리기만 하고 매매 판단은 하지 않는다.
import * as THREE from '../vendor/three.module.js';
import { GLTFLoader } from '../vendor/GLTFLoader.js';
import { clone } from '../vendor/SkeletonUtils.js';
import { Brain, loadBrain } from './brain.js';

const HIGH = 3.4;
const GAP = { x: 2.9, z: 3.9 };
const EYE = 1.62;
const HEAD_Y = 1.72;
const FACES = 6;
const folk = [];
const HEAD_R = 0.36;
const SHIRTS = [0x4f7cac, 0xb56576, 0x5b8e7d, 0xc58b4e, 0x7a6ba8, 0x3f8f9b, 0xa3703f, 0x6b7f4a];
const HAIR = [0x2b211c, 0x4a3022, 0x15161a, 0x6e4a2c];
const reduced = matchMedia('(prefers-reduced-motion: reduce)');

// 자리 배치. rows 는 뒷벽부터 앞으로 오는 줄이고, null 은 비워 두는 칸이다.
export const PLAN = { wide: [[0, 1, 2, 3], [4, 5, 6, 7]], tall: [[0, 1], [2, 3], [4, 5], [6, 7]], parts: [], shirts: SHIRTS };
function arrange(rows) {
  const cols = Math.max(...rows.map((r) => r.length));
  const w = cols * GAP.x + 1.6;
  const d = 5.6 + GAP.z * (rows.length - 1);
  const at = new Map();
  rows.forEach((r, j) => r.forEach((seat, i) => { if (seat !== null) at.set(seat, new THREE.Vector3((i - (cols - 1) / 2) * GAP.x, 0, 2.3 - d / 2 + j * GAP.z)); }));
  return { w, d, at };
}

function glowTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 64;
  const g = c.getContext('2d');
  const r = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  r.addColorStop(0, 'rgba(255,255,255,1)');
  r.addColorStop(0.25, 'rgba(255,255,255,.65)');
  r.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = r;
  g.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(c);
}

// Microsoft Rocketbox 의 인물(MIT). 앉아서 키보드에 손을 올린 자세로 미리 구워 두었다.
function person(i) {
  return folk[i] ??= (async () => {
    const at = (f) => new URL(`../people/${f}`, import.meta.url).href;
    const g = await new GLTFLoader().loadAsync(at(`p${i}.gltf`));
    const pic = async (f) => { const t = await new THREE.TextureLoader().loadAsync(at(f)); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t; };
    const [body, head, hair] = await Promise.all([pic(`p${i}-body.jpg`), pic(`p${i}-head.jpg`), i === 4 ? null : pic(`p${i}-hair.png`)]);
    g.scene.traverse((m) => {
      if (!m.isMesh) return;
      const what = m.material.name;
      m.material = new THREE.MeshStandardMaterial({ name: what, roughness: what === 'head' ? 0.62 : 0.85, map: { body, head, opacity: hair }[what] });
      if (what === 'opacity') { m.material.alphaTest = 0.35; m.material.side = THREE.DoubleSide; m.visible = !!hair; }
      m.castShadow = what !== 'opacity';
      m.receiveShadow = true;
      m.frustumCulled = false;
    });
    return g;
  })();
}

export function screenLines(worker) {
  if (worker.status === 'empty') return { title: '빈자리', lines: [worker.pending ?? '새 직원을 기다리는 중'] };
  if (!worker.screen) return { title: '화면 데이터 없음', lines: ['앱에서 받은 내용이 없습니다'] };
  return worker.screen;
}

function drawMonitor(canvas, worker) {
  const g = canvas.getContext('2d');
  const s = screenLines(worker);
  const { width: W, height: H } = canvas;
  g.fillStyle = '#0b1620';
  g.fillRect(0, 0, W, H);
  g.fillStyle = worker.screen ? '#17384d' : '#222a31';
  g.fillRect(0, 0, W, 58);
  g.font = '600 30px system-ui, sans-serif';
  g.fillStyle = '#eaf4fb';
  g.fillText(s.title, 20, 40, W - 40);
  g.font = '25px system-ui, sans-serif';
  g.fillStyle = '#b9d2e2';
  (s.lines ?? []).slice(0, 4).forEach((l, i) => g.fillText(l, 20, 98 + i * 36, W - 40));
  const v = (s.series ?? []).filter(Number.isFinite);
  if (v.length > 1) {
    const lo = Math.min(...v);
    const span = Math.max(...v) - lo || 1;
    g.strokeStyle = '#6fd3ff';
    g.lineWidth = 4;
    g.beginPath();
    v.forEach((y, i) => g.lineTo(20 + (i / (v.length - 1)) * (W - 40), H - 18 - ((y - lo) / span) * 70));
    g.stroke();
  }
}

export class OfficeScene {
  constructor(host, on, plan = PLAN, tall = false) {
    this.host = host;
    this.on = on;
    this.plan = plan;
    this.tall = tall;
    this.room = arrange(tall ? plan.tall : plan.wide);
    this.pace = 6;
    this.skip = false;
    this.mode = 'overview';
    this.armed = false;
    this.keys = new Set();
    this.seats = [];
    this.effects = [];
    this.yaw = 0;
    this.pitch = -0.08;
    this.near = null;
    this.fly = null;

    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    host.append(this.renderer.domElement);
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x111820);
    this.camera = new THREE.PerspectiveCamera(50, 1, 0.05, 80);
    this.glow = glowTexture();
    this.buildRoom();
    for (let i = 0; i < this.room.at.size; i++) this.seats.push(this.buildSeat(i));
    this.buildParts();
    this.buildGun();

    this.ac = new AbortController();
    this.bindInput();
    this.ro = new ResizeObserver(() => this.resize());
    this.ro.observe(host);
    this.resize();
    this.last = performance.now();
    // 화면 밖에 있을 때는 그리지 않는다.
    this.io = new IntersectionObserver(([x]) => { this.last = performance.now(); this.renderer.setAnimationLoop(x.isIntersecting ? (t) => this.tick(t) : null); });
    this.io.observe(host);
  }

  at(seat) { return this.room.at.get(seat).clone(); }

  mesh(geo, color, parent, x = 0, y = 0, z = 0, opts = {}) {
    const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color, roughness: 0.75, ...opts }));
    m.position.set(x, y, z);
    m.castShadow = m.receiveShadow = true;
    parent.add(m);
    return m;
  }

  buildRoom() {
    const { w, d } = this.room;
    const h = HIGH;
    const box = (a, b, c) => new THREE.BoxGeometry(a, b, c);
    this.scene.add(new THREE.HemisphereLight(0xdcebf5, 0x4a3d33, 1.5));
    const sun = new THREE.DirectionalLight(0xfff0d8, 2);
    sun.position.set(-5, 11, 6);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    const far = Math.max(w, d) * 0.62;
    Object.assign(sun.shadow.camera, { left: -far, right: far, top: far, bottom: -far });
    sun.shadow.bias = -0.0005;
    this.scene.add(sun);
    this.mesh(box(w, 0.1, d), 0x8a7763, this.scene, 0, -0.05, 0);
    this.mesh(box(w - 1, 0.02, d - 2.6), 0x40576a, this.scene, 0, 0.005, -0.2, { roughness: 1 });
    this.mesh(box(w, h, 0.12), 0xd9d4ca, this.scene, 0, h / 2, -d / 2);
    this.mesh(box(0.12, h, d), 0xcfcabf, this.scene, -w / 2, h / 2, 0);
    this.mesh(box(0.12, h, d), 0xcfcabf, this.scene, w / 2, h / 2, 0);
    // 가운데는 전광판, 양옆은 창문.
    const wide = Math.min(6, w * 0.46);
    const sheet = document.createElement('canvas');
    sheet.width = 1024;
    sheet.height = 300;
    const tex = new THREE.CanvasTexture(sheet);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 8;
    this.sign = { sheet, tex };
    this.mesh(box(wide + 0.16, wide * 0.293 + 0.16, 0.08), 0x1c2126, this.scene, 0, 2.2, -d / 2 + 0.1);
    const face = new THREE.Mesh(new THREE.PlaneGeometry(wide, wide * 0.293), new THREE.MeshBasicMaterial({ map: tex }));
    face.position.set(0, 2.2, -d / 2 + 0.15);
    this.scene.add(face);
    this.board({});
    for (const side of [-1, 1]) for (let x = wide / 2 + 1.7; x < w / 2 - 1.2; x += 2.7) this.pane(side * x);
    for (const [x, z] of [[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([a, b]) => [a * (w / 2 - 0.6), b * (d / 2 - 0.7)])) {
      this.mesh(new THREE.CylinderGeometry(0.28, 0.2, 0.5, 16), 0xe6dfd2, this.scene, x, 0.25, z);
      for (let i = 0; i < 6; i++) {
        const leaf = this.mesh(new THREE.SphereGeometry(0.24, 10, 8), i % 2 ? 0x4d7d54 : 0x3d6b46, this.scene,
          x + Math.cos(i) * 0.2, 0.75 + (i % 3) * 0.24, z + Math.sin(i) * 0.2);
        leaf.scale.set(0.8, 1.4, 0.8);
      }
    }
  }

  pane(x) {
    const z = -this.room.d / 2;
    const box = (a, b, c) => new THREE.BoxGeometry(a, b, c);
    this.mesh(box(2.3, 1.5, 0.06), 0xffffff, this.scene, x, 1.95, z + 0.08);
    this.mesh(box(2.14, 1.34, 0.06), 0x9cc9e6, this.scene, x, 1.95, z + 0.1, { emissive: 0x6fa9cc, emissiveIntensity: 0.55 });
    this.mesh(box(0.05, 1.34, 0.08), 0xffffff, this.scene, x, 1.95, z + 0.11);
  }

  // 파트마다 바닥 색을 나누고 앞쪽 바닥에 이름을 적는다.
  buildParts() {
    for (const p of (this.tall && this.plan.tallParts) || this.plan.parts) {
      const at = p.seats.map((s) => this.at(s));
      const lo = Math.min(...at.map((v) => v.x)) - GAP.x / 2 + 0.12;
      const hi = Math.max(...at.map((v) => v.x)) + GAP.x / 2 - 0.12;
      const z = at[0].z;
      this.mesh(new THREE.BoxGeometry(hi - lo, 0.02, 3.7), p.color, this.scene, (lo + hi) / 2, 0.012, z + 0.95, { roughness: 1 });
      const c = document.createElement('canvas');
      c.width = 512;
      c.height = 72;
      const g = c.getContext('2d');
      g.font = '700 54px system-ui, "Apple SD Gothic Neo", sans-serif';
      g.textAlign = 'center';
      g.textBaseline = 'middle';
      g.fillStyle = '#fff';
      g.fillText(p.name, 256, 40, 500);
      const tex = new THREE.CanvasTexture(c);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = 8;
      const name = new THREE.Mesh(new THREE.PlaneGeometry(3.4, 0.48), new THREE.MeshBasicMaterial({ map: tex, transparent: true, opacity: 0.92, depthWrite: false }));
      name.rotation.x = -Math.PI / 2;
      name.position.set((lo + hi) / 2, 0.03, z + 2.0);
      this.scene.add(name);
    }
  }

  // 뒷벽 전광판. 지금 무엇을 두고 판단하는지 보여 준다.
  board({ small = '지금 보는 것', big = '기다리는 중', series = [] }) {
    const { sheet, tex } = this.sign;
    const g = sheet.getContext('2d');
    const { width: W, height: H } = sheet;
    g.fillStyle = '#0b1620';
    g.fillRect(0, 0, W, H);
    const v = series.filter(Number.isFinite);
    if (v.length > 1) {
      const lo = Math.min(...v);
      const span = Math.max(...v) - lo || 1;
      g.strokeStyle = '#2f6f92';
      g.lineWidth = 6;
      g.beginPath();
      v.forEach((y, i) => g.lineTo(30 + (i / (v.length - 1)) * (W - 60), H - 24 - ((y - lo) / span) * 110));
      g.stroke();
    }
    g.textAlign = 'center';
    g.font = '40px system-ui, "Apple SD Gothic Neo", sans-serif';
    g.fillStyle = '#9fc3d8';
    g.fillText(small, W / 2, 62, W - 60);
    g.font = '700 74px system-ui, "Apple SD Gothic Neo", sans-serif';
    g.fillStyle = '#ffe3a1';
    g.fillText(big, W / 2, 158, W - 60);
    tex.needsUpdate = true;
  }

  // 의견 하나가 빛이 되어 다른 자리로 날아간다. 찬성은 초록, 반대는 분홍.
  pass(from, to, vote) {
    if (reduced.matches || !this.room.at.has(from) || !this.room.at.has(to)) return;
    const up = new THREE.Vector3(0, HEAD_Y, 0.86);
    const a = this.at(from).add(up);
    const b = this.at(to).add(up);
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.glow, color: vote > 0 ? 0x54f5d6 : 0xff8f9e, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
    s.scale.setScalar(0.35 + Math.min(1, Math.abs(vote)) * 0.5);
    s.position.copy(a);
    this.scene.add(s);
    this.effects.push({ t: 0, life: 1.1, step: (k) => { s.position.lerpVectors(a, b, k); s.position.y += Math.sin(k * Math.PI) * 1.3; }, end: () => { this.scene.remove(s); s.material.dispose(); } });
  }

  buildSeat(i) {
    const root = new THREE.Group();
    root.position.copy(this.at(i));
    this.scene.add(root);
    const box = (a, b, c) => new THREE.BoxGeometry(a, b, c);
    this.mesh(box(2, 0.07, 0.95), 0xb98b5e, root, 0, 0.76, 0);
    for (const x of [-0.92, 0.92]) this.mesh(box(0.07, 0.74, 0.85), 0x3a4249, root, x, 0.37, 0);
    this.mesh(box(1.18, 0.74, 0.05), 0x1c2126, root, 0, 1.27, -0.27);
    this.mesh(box(0.08, 0.2, 0.08), 0x1c2126, root, 0, 0.88, -0.29);
    this.mesh(box(0.42, 0.02, 0.24), 0x1c2126, root, 0, 0.8, -0.27);
    this.mesh(box(0.62, 0.03, 0.2), 0xe4e6e7, root, 0, 0.81, 0.2);
    this.mesh(new THREE.CylinderGeometry(0.06, 0.05, 0.13, 14), this.shirt(i), root, 0.72, 0.86, 0.12);
    const canvas = document.createElement('canvas');
    canvas.width = 512;
    canvas.height = 312;
    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 8;
    const monitor = new THREE.Mesh(new THREE.PlaneGeometry(1.1, 0.67), new THREE.MeshBasicMaterial({ map: tex }));
    monitor.position.set(0, 1.27, -0.24);
    monitor.userData = { seat: i, part: 'monitor' };
    root.add(monitor);
    const chair = new THREE.Group();
    chair.position.set(0, 0, 0.92);
    root.add(chair);
    this.mesh(box(0.54, 0.09, 0.5), this.shirt(i), chair, 0, 0.44, 0);
    this.mesh(box(0.5, 0.42, 0.06), this.shirt(i), chair, 0, 0.8, 0.27);
    this.mesh(new THREE.CylinderGeometry(0.035, 0.035, 0.42, 10), 0x82898f, chair, 0, 0.27, 0);
    this.mesh(new THREE.CylinderGeometry(0.29, 0.31, 0.05, 5), 0x82898f, chair, 0, 0.05, 0);
    return { root, canvas, tex, monitor, chair, person: null, worker: { seat: i, status: 'empty' }, workerId: undefined };
  }

  shirt(i) { return this.plan.shirts[i % this.plan.shirts.length]; }

  // 실제 모델이 오기 전에는 단순한 몸으로 자리를 지키고, 오면 바꾼다. 모델을 못 받아도 방은 그대로 쓸 수 있다.
  async dress(p, i) {
    try {
      const g = await person(i % FACES);
      if (p.gone) return;
      const body = clone(g.scene);
      body.rotation.y = Math.PI;
      body.position.set(0, -0.06, -0.06);
      body.traverse((m) => { if (m.isMesh) { m.userData = { seat: i, part: 'body' }; if (m.isSkinnedMesh) m.computeBoundingSphere(); } });
      const mix = new THREE.AnimationMixer(body);
      const clip = mix.clipAction(g.animations[0]);
      clip.play();
      clip.time = (i * 1.37) % 8;
      for (const m of [...p.g.children]) if (m !== p.head) { p.g.remove(m); this.free(m); }
      if (p.plain) { p.head.remove(p.plain); this.free(p.plain); p.plain = null; }
      p.g.add(body);
      p.mix = mix;
      p.arms = ['L', 'R'].map((s) => body.getObjectByName(`Bip01_${s}_Forearm`));
      p.real = true;
    } catch (err) { console.warn('인물 모델을 받지 못해 단순한 모습으로 둡니다', err); }
  }

  buildPerson(seat, worker) {
    const i = worker.seat;
    const g = new THREE.Group();
    g.position.set(0, 0, 0.86);
    const tag = (m, part) => { m.userData = { seat: i, part }; return m; };
    const skin = 0xe0ad8a;
    const torso = tag(this.mesh(new THREE.CapsuleGeometry(0.23, 0.32, 6, 16), this.shirt(i), g, 0, 0.86, 0.02), 'body');
    torso.scale.set(1.08, 1, 0.76);
    this.mesh(new THREE.CylinderGeometry(0.075, 0.085, 0.14, 12), skin, g, 0, 1.18, 0);
    const arms = [];
    for (const s of [-1, 1]) {
      const thigh = tag(this.mesh(new THREE.CapsuleGeometry(0.09, 0.32, 4, 10), 0x2f3e50, g, s * 0.13, 0.6, -0.2), 'body');
      thigh.rotation.x = Math.PI / 2;
      tag(this.mesh(new THREE.CapsuleGeometry(0.075, 0.34, 4, 10), 0x2f3e50, g, s * 0.13, 0.32, -0.42), 'body');
      this.mesh(new THREE.BoxGeometry(0.13, 0.08, 0.25), 0x1d1d20, g, s * 0.13, 0.05, -0.47);
      const arm = new THREE.Group();
      arm.position.set(s * 0.29, 1.03, 0);
      g.add(arm);
      const upper = tag(this.mesh(new THREE.CapsuleGeometry(0.065, 0.2, 4, 10), this.shirt(i), arm, 0, -0.1, -0.07), 'body');
      upper.rotation.x = 0.6;
      const fore = tag(this.mesh(new THREE.CapsuleGeometry(0.05, 0.28, 4, 10), skin, arm, -s * 0.05, -0.18, -0.32), 'body');
      fore.rotation.x = Math.PI / 2;
      this.mesh(new THREE.SphereGeometry(0.06, 10, 8), skin, arm, -s * 0.09, -0.18, -0.53);
      arms.push(arm);
    }
    const head = new THREE.Group();
    head.position.y = HEAD_Y;
    g.add(head);
    if (worker.kind === 'staff') {
      // 신경망 없이 정해진 규칙대로 일하는 직원은 보통 머리로 그려 초파리 직원과 구별한다.
      const full = tag(this.mesh(new THREE.SphereGeometry(0.27, 24, 18), skin, head, 0, -0.06, 0), 'head');
      full.scale.set(0.95, 1.05, 0.95);
      tag(this.mesh(new THREE.SphereGeometry(0.285, 24, 12, 0, Math.PI * 2, 0, Math.PI * 0.52), HAIR[i % 4], head, 0, -0.03, 0.03), 'head');
      for (const s of [-1, 1]) this.mesh(new THREE.SphereGeometry(0.03, 10, 8), 0x1a1a1d, head, s * 0.1, -0.09, -0.25);
      const plain = new THREE.Group();
      plain.add(...head.children);
      head.add(plain);
      seat.root.add(g);
      const s = { g, head, arms, plain, brain: null, brainKey: '' };
      this.dress(s, i);
      return s;
    }
    const plain = new THREE.Group();
    head.add(plain);
    plain.position.y = 1.5 - HEAD_Y;
    const glass = tag(new THREE.Mesh(new THREE.SphereGeometry(HEAD_R, 32, 24), new THREE.MeshStandardMaterial({
      color: 0xbfe4ff, transparent: true, opacity: 0.17, roughness: 0.1, depthWrite: false,
    })), 'head');
    glass.scale.set(1, 1.02, 0.95);
    plain.add(glass);
    // 얼굴 아래쪽과 뒷머리 띠만 남기고 위쪽은 투명하게 두어 뇌가 보이게 한다.
    const jaw = this.mesh(new THREE.SphereGeometry(HEAD_R * 0.97, 28, 12, 0, Math.PI * 2, Math.PI * 0.68, Math.PI * 0.32), skin, plain);
    jaw.scale.z = 0.95;
    const band = this.mesh(new THREE.TorusGeometry(HEAD_R * 0.83, 0.035, 8, 32, Math.PI), HAIR[i % 4], plain, 0, -0.18, 0);
    band.rotation.x = Math.PI / 2;
    for (const s of [-1, 1]) {
      this.mesh(new THREE.SphereGeometry(0.035, 10, 8), 0x1a1a1d, plain, s * 0.12, -0.06, -0.325);
      this.mesh(new THREE.SphereGeometry(0.06, 10, 8), skin, plain, s * 0.355, -0.1, 0);
    }
    // 머리 위에 떠 있는 뇌를 눌러도 회로가 열린다.
    head.add(tag(new THREE.Mesh(new THREE.SphereGeometry(0.3, 12, 8), new THREE.MeshBasicMaterial({ transparent: true, opacity: 0, depthWrite: false })), 'head'));
    const p = { g, head, arms, plain, brain: null, brainKey: '' };
    seat.root.add(g);
    this.dress(p, i);
    return p;
  }

  // 실제 초파리 뇌(Janelia Male CNS)를 머리 위에 띄운다. 신경의 모양과 자리는 측정값 그대로이고, 밝기만 이 직원 신경망의 값이다.
  async buildBrain(p, circuit) {
    if (p.brain) { p.head.remove(p.brain.group); p.brain.dispose(); p.brain = null; }
    if (!circuit?.nodes?.length) return;
    const key = p.brainKey;
    try {
      const data = await loadBrain();
      if (p.gone || key !== p.brainKey) return;
      const b = new Brain(data, { lite: true });
      b.group.scale.setScalar(0.36);
      b.group.rotation.x = 0.35;
      p.head.add(b.group);
      p.brain = b;
      p.show?.();
    } catch (err) { console.warn('뇌 자료를 받지 못했습니다', err); }
  }

  setWorkers(workers) {
    for (const seat of this.seats) {
      const i = this.seats.indexOf(seat);
      const w = workers.find((x) => x.seat === i) ?? { seat: i, status: 'empty' };
      const id = w.status === 'empty' ? null : w.id;
      if (id !== seat.workerId) {
        if (seat.person) { seat.person.gone = true; seat.root.remove(seat.person.g); seat.person.brain?.dispose(); this.free(seat.person.g); }
        seat.person = id === null ? null : this.buildPerson(seat, w);
        if (seat.workerId === null && id !== null) { this.on.arrive?.(i); this.grow(seat.person); }
        seat.workerId = id;
      }
      seat.worker = w;
      const p = seat.person;
      if (p) {
        const key = JSON.stringify([(w.circuit?.nodes ?? []).map((n) => [n.id, n.kind]), (w.circuit?.edges ?? []).map((e) => [e.from, e.to])]);
        if (key !== p.brainKey) { p.brainKey = key; this.buildBrain(p, w.circuit); }
        p.show = () => p.brain?.set(w.circuit, w.activity, w.opinion);
        p.show();
      }
      const drawn = JSON.stringify([w.status, w.screen]);
      if (drawn !== seat.drawn) { drawMonitor(seat.canvas, w); seat.tex.needsUpdate = true; seat.drawn = drawn; }
    }
  }

  // 새로 온 직원은 의자에 앉으며 나타난다.
  grow(p) {
    if (reduced.matches) return;
    p.g.position.y = 0.5;
    this.effects.push({ t: 0, life: 0.7, step: (k) => { const e = 1 - (1 - k) ** 3; p.g.position.y = 0.5 * (1 - e); p.g.scale.setScalar(0.6 + 0.4 * e); }, end: () => { p.g.position.y = 0; p.g.scale.setScalar(1); } });
  }

  buildGun() {
    const gun = new THREE.Group();
    this.mesh(new THREE.BoxGeometry(0.07, 0.09, 0.36), 0xf08a24, gun, 0, 0, 0);
    this.mesh(new THREE.CylinderGeometry(0.028, 0.028, 0.14, 12), 0x2b8fd6, gun, 0, 0.01, -0.23).rotation.x = Math.PI / 2;
    this.mesh(new THREE.BoxGeometry(0.06, 0.17, 0.08), 0x2b8fd6, gun, 0, -0.11, 0.1).rotation.x = -0.25;
    gun.traverse((m) => { m.castShadow = false; });
    gun.position.set(0.27, -0.23, -0.55);
    gun.visible = false;
    this.gun = gun;
    this.camera.add(gun);
    this.scene.add(this.camera);
  }

  setArmed(v) {
    this.armed = v && this.mode === 'inside';
    this.gun.visible = this.armed;
    this.renderer.domElement.style.cursor = this.armed ? 'crosshair' : '';
  }

  enter(seatIndex) {
    this.mode = 'inside';
    const p = Number.isInteger(seatIndex) ? this.at(seatIndex).add(new THREE.Vector3(1.15, EYE, 2.1)) : new THREE.Vector3(0, EYE, this.room.d / 2 - 0.6);
    this.yaw = Number.isInteger(seatIndex) ? 0.55 : 0;
    this.pitch = -0.12;
    this.pace = 6;
    this.flyTo(p);
  }

  // 말하는 직원을 천천히 따라간다.
  watch(i) {
    this.enter(i);
    this.pitch = 0.03;
    this.pace = 2.6;
  }

  goToMonitor(i) {
    this.pace = 6;
    this.yaw = 0.62;
    this.pitch = -0.2;
    this.flyTo(this.at(i).add(new THREE.Vector3(0.85, EYE, 0.95)));
  }

  leave() {
    this.mode = 'overview';
    this.keys.clear();
    this.setArmed(false);
    this.near = null;
    this.on.near(null);
    this.fly = null;
    this.resize();
  }

  flyTo(p) {
    if (reduced.matches) { this.camera.position.copy(p); this.fly = null; } else this.fly = p;
  }

  press(key, down) {
    if (down && this.mode === 'inside') { this.keys.add(key); this.fly = null; this.on.moved?.(); } else this.keys.delete(key);
  }

  bindInput() {
    const el = this.renderer.domElement;
    const o = { signal: this.ac.signal };
    const map = { KeyW: 'f', ArrowUp: 'f', KeyS: 'b', ArrowDown: 'b', KeyA: 'l', ArrowLeft: 'l', KeyD: 'r', ArrowRight: 'r' };
    const typing = (e) => e.target.closest?.('input, textarea, select, [contenteditable]');
    addEventListener('keydown', (e) => {
      if (this.mode !== 'inside' || typing(e) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (map[e.code]) { e.preventDefault(); this.press(map[e.code], true); }
    }, o);
    addEventListener('keyup', (e) => { if (map[e.code]) this.press(map[e.code], false); }, o);
    addEventListener('blur', () => this.keys.clear(), o);
    let drag = null;
    el.addEventListener('pointerdown', (e) => { drag = { x: e.clientX, y: e.clientY, moved: 0 }; el.setPointerCapture(e.pointerId); }, o);
    el.addEventListener('pointermove', (e) => {
      if (!drag) return;
      const dx = e.clientX - drag.x;
      const dy = e.clientY - drag.y;
      drag.x = e.clientX; drag.y = e.clientY;
      drag.moved += Math.abs(dx) + Math.abs(dy);
      if (this.mode === 'inside' && drag.moved > 5) {
        this.on.moved?.();
        this.yaw += dx * 0.004;
        this.pitch = Math.min(1, Math.max(-1.1, this.pitch + dy * 0.004));
      }
    }, o);
    el.addEventListener('pointerup', (e) => {
      const click = drag && drag.moved <= 5;
      drag = null;
      if (click) this.click(e);
    }, o);
    el.addEventListener('pointercancel', () => { drag = null; }, o);
  }

  pick(e) {
    const r = this.renderer.domElement.getBoundingClientRect();
    const ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2), this.camera);
    const hit = ray.intersectObjects(this.scene.children, true).find((h) => h.object.isMesh && !this.inGun(h.object));
    return hit?.object.userData.part ? { ...hit.object.userData, point: hit.point } : { point: hit?.point };
  }

  inGun(o) { return o.parent === this.gun; }

  click(e) {
    const hit = this.pick(e);
    if (this.mode === 'overview') { this.on.enter(hit.seat); return; }
    if (this.armed) {
      this.shot(hit.point);
      if (hit.seat !== undefined && hit.part !== 'monitor') this.on.shoot(hit.seat, hit.point);
      return;
    }
    if (hit.part === 'head' || hit.part === 'body') this.on.head(hit.seat);
    else if (hit.part === 'monitor') { this.goToMonitor(hit.seat); this.on.monitor(hit.seat); }
  }

  shot(point) {
    if (!point) return;
    const from = this.gun.getWorldPosition(new THREE.Vector3());
    const dart = this.mesh(new THREE.SphereGeometry(0.05, 8, 6), 0xffc23d, this.scene);
    this.effects.push({ t: 0, life: 0.13, step: (k) => dart.position.lerpVectors(from, point, k), end: () => { this.scene.remove(dart); this.free(dart); } });
  }

  // 맞은 자리에서 붉은 액체가 튀고, 직원이 의자에서 쓰러진다. 바닥 자국은 잠시 뒤 사라진다.
  poof(seatIndex, point) {
    const { person: p, root } = this.seats[seatIndex];
    if (!p || reduced.matches) return Promise.resolve();
    const from = point ? root.worldToLocal(point.clone()) : new THREE.Vector3(0, 1.12, 0.72);
    const side = from.x >= 0 ? -1 : 1;
    const back = this.camera.getWorldPosition(new THREE.Vector3()).sub(root.localToWorld(from.clone())).setY(0).normalize();
    const red = new THREE.MeshStandardMaterial({ color: 0xb00d17, roughness: 0.18, metalness: 0.05 });
    const ball = new THREE.SphereGeometry(1, 7, 5);
    const flat = new THREE.CircleGeometry(1, 14);
    const drops = Array.from({ length: 280 }, (_, i) => {
      const m = new THREE.Mesh(ball, red);
      const a = i * 2.39996;
      const push = 0.5 + ((i * 37) % 17) / 9;
      m.userData.v = new THREE.Vector3(Math.cos(a) * push * 0.75, 0.5 + ((i * 23) % 13) / 5, Math.sin(a) * push * 0.75).addScaledVector(back, i % 3 ? 0.7 : -1.5);
      const size = 0.0045 + (((i * 13) % 17) / 17) ** 3 * 0.016;
      m.scale.set(size, size, size);
      m.userData.size = size;
      m.userData.v.multiplyScalar(0.55 + ((i * 7) % 10) / 12);
      m.position.copy(from);
      root.add(m);
      return m;
    });
    // 맞은 자리에 남는 얼룩은 몸과 함께 움직인다.
    const wound = new THREE.Mesh(ball, red);
    wound.scale.set(0.062, 0.085, 0.04);
    const up = new THREE.Vector3(0, 1, 0);
    const along = new THREE.Vector3();
    wound.position.copy(p.g.worldToLocal(root.localToWorld(from.clone())));
    p.g.add(wound);
    // 터지는 순간의 붉은 안개.
    const mist = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.glow, color: 0xc20f1c, transparent: true, depthWrite: false }));
    mist.position.copy(from);
    root.add(mist);
    this.effects.push({ t: 0, life: 0.55, step: (k) => { mist.scale.setScalar(0.2 + 0.95 * Math.sqrt(k)); mist.material.opacity = 0.95 * (1 - k); }, end: () => { root.remove(mist); mist.material.dispose(); } });
    const spots = [];
    if (p.mix) p.mix.timeScale = 0;
    p.brain?.set({ nodes: [] });
    this.effects.push({
      t: 0, life: 1.6,
      step: (k, dt) => {
        for (const d of drops) {
          if (!d.visible) continue;
          d.userData.v.y -= 7 * dt;
          const z0 = d.position.z;
          d.position.addScaledVector(d.userData.v, dt);
          const { x, y, z } = d.position;
          // 빠를수록 길게 늘어난다.
          const speed = d.userData.v.length();
          d.quaternion.setFromUnitVectors(up, along.copy(d.userData.v).divideScalar(speed || 1));
          d.scale.set(d.userData.size * 0.75, d.userData.size * (1 + speed * 0.75), d.userData.size * 0.75);
          const desk = Math.abs(x) < 0.98 && Math.abs(z) < 0.46;
          const onScreen = z0 > -0.23 && z <= -0.23 && Math.abs(x) < 0.55 && Math.abs(y - 1.27) < 0.34;
          if (onScreen || y < (desk ? 0.8 : 0.02)) {
            d.visible = false;
            const spot = new THREE.Mesh(flat, red);
            const big = d.userData.size * (1.8 + (spots.length % 5) * 0.8);
            if (onScreen) spot.position.set(x, y, -0.232);
            else { spot.rotation.x = -Math.PI / 2; spot.position.set(x, (desk ? 0.8 : 0.026) + spots.length * 0.00015, z); }
            spot.scale.set(big, big * (onScreen ? 1.5 : 0.8), 1);
            spots.push(spot);
            root.add(spot);
          }
        }
      },
      end: () => {
        for (const d of drops) root.remove(d);
        const dry = red.clone();
        dry.transparent = true;
        for (const s of spots) s.material = dry;
        this.effects.push({ t: 0, life: 12, step: (k) => { dry.opacity = Math.min(1, (1 - k) * 2.5); }, end: () => { for (const s of spots) root.remove(s); ball.dispose(); flat.dispose(); red.dispose(); dry.dispose(); } });
      },
    });
    return new Promise((done) => this.effects.push({
      t: 0, life: 2.3,
      step: (k) => {
        const hit = Math.min(1, k * 9);
        const fall = Math.min(1, Math.max(0, k - 0.1) / 0.4);
        const e = fall * fall;
        p.g.rotation.set(0.16 * hit * (1 - e) - 0.25 * e, 0, side * 1.42 * e);
        p.g.position.set(-side * 0.62 * e, 0.16 * e, 0.86 + 0.25 * e);
        if (p.brain) p.brain.group.scale.setScalar(0.36 * Math.max(0.001, 1 - k * 2.2));
        if (fall >= 1 && !p.down) { p.down = true; this.on.thud?.(); }
        if (k > 0.86) p.g.position.y = 0.16 - (k - 0.86) * 4;
      },
      end: done,
    }));
  }

  // 교체가 거절되면 직원을 원래 자리로 되돌린다.
  restore(seatIndex) {
    const p = this.seats[seatIndex].person;
    const g = p?.g;
    if (!g) return;
    p.down = false;
    if (p.mix) p.mix.timeScale = 1;
    p.brain?.group.scale.setScalar(0.36);
    p.show?.();
    g.position.set(0, 0, 0.86);
    g.rotation.set(0, 0, 0);
    g.scale.setScalar(1);
  }

  resize() {
    const { clientWidth: w, clientHeight: h } = this.host;
    if (!w || !h) return;
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    if (this.mode === 'overview') {
      // 방 네 귀퉁이가 모두 들어올 때까지 뒤로 물러난다.
      const { w: rw, d: rd } = this.room;
      const way = new THREE.Vector3(0, 1, rd > rw ? 0.4 : 0.6).normalize();
      const edge = [-1, 1].flatMap((x) => [[0, 1], [0, -1], [HIGH, -1]].map(([y, z]) => new THREE.Vector3((x * rw) / 2, y, (z * rd) / 2)));
      const see = new THREE.Vector3();
      for (let far = 6; far < 80; far += 0.4) {
        see.set(0, 0, rd > rw ? 0 : 0.35);
        this.camera.position.copy(see).addScaledVector(way, far);
        this.camera.lookAt(see);
        this.camera.updateMatrixWorld();
        if (edge.every((v) => { const p = v.clone().project(this.camera); return Math.abs(p.x) < 0.985 && p.y < 1.02 && p.y > -0.985; })) break;
      }
    }
  }

  move(dt) {
    if (this.fly) {
      this.camera.position.lerp(this.fly, 1 - Math.exp(-this.pace * dt));
      if (this.camera.position.distanceTo(this.fly) < 0.02) this.fly = null;
    }
    const f = (this.keys.has('f') ? 1 : 0) - (this.keys.has('b') ? 1 : 0);
    const s = (this.keys.has('r') ? 1 : 0) - (this.keys.has('l') ? 1 : 0);
    if (f || s) {
      const v = new THREE.Vector3(s, 0, -f).normalize().applyAxisAngle(new THREE.Vector3(0, 1, 0), this.yaw).multiplyScalar(3 * dt);
      const free = (x, z) => Math.abs(x) < this.room.w / 2 - 0.4 && Math.abs(z) < this.room.d / 2 - 0.4
        && !this.seats.some(({ root: { position: q } }) => Math.abs(x - q.x) < 1.15 && z > q.z - 0.65 && z < q.z + 0.6)
        && !this.seats.some(({ root: { position: q } }) => Math.hypot(x - q.x, z - q.z - 0.9) < 0.5);
      const c = this.camera.position;
      if (free(c.x + v.x, c.z)) c.x += v.x;
      if (free(c.x, c.z + v.z)) c.z += v.z;
      c.y = EYE;
    }
    this.camera.rotation.set(this.pitch, this.yaw, 0, 'YXZ');
    this.checkNear();
  }

  checkNear() {
    const c = this.camera.position;
    const dir = this.camera.getWorldDirection(new THREE.Vector3());
    let best = null;
    let bestD = 1.9;
    this.seats.forEach((s, i) => {
      const to = s.monitor.getWorldPosition(new THREE.Vector3()).sub(c);
      const d = to.length();
      if (d < bestD && c.z > s.root.position.z && to.normalize().dot(dir) > 0.75) { best = i; bestD = d; }
    });
    if (best !== this.near) { this.near = best; this.on.near(best); }
  }

  tick(t) {
    // 위에서 볼 때는 초당 30장이면 충분하다.
    if (this.mode === 'overview' && !this.effects.length && (this.skip = !this.skip)) return;
    const dt = Math.min(0.05, (t - this.last) / 1000);
    this.last = t;
    if (this.mode === 'inside') this.move(dt);
    for (const s of this.seats) {
      if (!s.person) continue;
      s.person.brain?.tick(dt, reduced.matches ? 0 : t, this.renderer.getPixelRatio() * this.host.clientHeight);
      if (!reduced.matches) s.person.mix?.update(dt);
      if (!reduced.matches && s.worker.status === 'working' && !s.worker.idle) {
        s.person.arms.forEach((a, i) => { a.rotation[s.person.real ? 'z' : 'x'] += s.person.real ? Math.sin(t * 0.022 + i * 2.6 + s.worker.seat) * (s.worker.busy ? 0.05 : 0.012) : 0; if (!s.person.real) a.rotation.x = Math.sin(t * (s.worker.busy ? 0.02 : 0.009) + s.worker.seat * 1.7 + i * 2.2) * (s.worker.busy ? 0.09 : 0.035); });
      }
    }
    for (const e of [...this.effects]) {
      e.t += dt;
      e.step(Math.min(1, e.t / e.life), dt);
      if (e.t >= e.life) { this.effects.splice(this.effects.indexOf(e), 1); e.end(); }
    }
    this.renderer.render(this.scene, this.camera);
    this.on.frame();
  }

  // 이름표를 붙일 화면 좌표. 카메라 뒤에 있으면 null.
  labelAt(i) {
    const v = new THREE.Vector3(0, HEAD_Y + 0.36, 0.86).add(this.at(i)).project(this.camera);
    if (v.z > 1 || Math.abs(v.x) > 1.1 || Math.abs(v.y) > 1.1) return null;
    return { x: ((v.x + 1) / 2) * this.host.clientWidth, y: ((1 - v.y) / 2) * this.host.clientHeight };
  }

  // 인물의 모양과 그림은 여럿이 함께 쓰므로 지우지 않는다.
  free(o) {
    o.traverse((m) => { if (m.isSkinnedMesh || m.isBone) return; m.geometry?.dispose(); m.material?.dispose?.(); });
  }

  dispose() {
    this.renderer.setAnimationLoop(null);
    this.ac.abort();
    this.ro.disconnect();
    this.io.disconnect();
    this.sign.tex.dispose();
    for (const s of this.seats) if (s.person) { s.person.gone = true; s.person.brain?.dispose(); if (s.person.brain) s.person.head.remove(s.person.brain.group); }
    this.free(this.scene);
    this.seats.forEach((s) => s.tex.dispose());
    this.glow.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}
