/**
 * Drobne życie: krople spod okapów, nartniki na kałużach, roje muszek i opadające igły oraz liście.
 *
 * Każdy rodzaj to jedno polecenie rysowania. Liczymy tylko to, co jest blisko gracza. Nic tu nie rzuca cienia
 * i nie ma kolizji, więc spacer działa tak samo bez tego modułu (?zycie=nie).
 */
import {
  BufferAttribute, BufferGeometry, Color, DoubleSide, InstancedMesh, type Material, Matrix4, MeshBasicMaterial, MeshStandardMaterial, Points,
  PointsMaterial, Quaternion, type Scene, ShaderMaterial, UniformsLib, UniformsUtils, Vector2, Vector3, type WebGLRenderer,
} from 'three';
import type { CollisionWorld } from './collision.ts';
import { patchLight, skyColors } from './light.ts';
import type { Puddle } from './reflections.ts';
import { addRing, RINGS } from './rings.ts';

/** Z blender/drips.py: gdzie spada, wysokość celu i okapu, czy pod spodem jest woda. */
export type Drip = { x: number; z: number; y: number; top: number; water: boolean };
/** Maska wody: 120 x 90 m, 128 = brzeg, więcej = głębiej. */
export type WaterMap = { width: number; height: number; level: Uint8Array };
type Surroundings = { collision: CollisionWorld; puddles: Puddle[]; drips: Drip[]; water: WaterMap };

const between = (a: number, b: number): number => a + (b - a) * Math.random();
const UP = new Vector3(0, 1, 0);
const HIDDEN = new Matrix4().makeScale(0, 0, 0);

export class Life {
  private readonly parts: { update(eye: Vector3, delta: number, ahead: Vector3): void }[];

  constructor(scene: Scene, renderer: WebGLRenderer, around: Surroundings, lowPower: boolean) {
    this.parts = [
      new Drips(scene, around.drips),
      new Striders(scene, around),
      new Midges(scene, renderer, around, lowPower),
      new Falling(scene, around, lowPower),
    ];
  }

  /** ahead: kierunek patrzenia, żeby liście spadały tam, gdzie je widać. */
  update(eye: Vector3, delta: number, ahead: Vector3): void {
    RINGS.uRingTime.value += delta;
    for (const part of this.parts) part.update(eye, delta, ahead);
  }
}

/** Siatka z wielu sztuk, widoczna zawsze (sztuki są rozrzucone wokół gracza) i bez cienia. */
function swarmMesh(scene: Scene, geometry: BufferGeometry, material: Material, count: number): InstancedMesh {
  const mesh = new InstancedMesh(geometry, material, count);
  for (let i = 0; i < count; i++) mesh.setMatrixAt(i, HIDDEN);
  mesh.name = 'zycie';
  mesh.frustumCulled = false;
  scene.add(mesh);
  return mesh;
}

/** Trójkąty z listy punktów: po trzy na trójkąt, normalne płaskie. */
function triangles(points: number[][]): BufferGeometry {
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(new Float32Array(points.flat()), 3));
  geometry.computeVertexNormals();
  return geometry;
}

// --- Krople -------------------------------------------------------------------------------

const GRAVITY = 9.8;
const DRIP_RANGE = 16;

/** Kropla wisi, odrywa się i przyspiesza jak w naturze. W locie widać ją jako krótką, jasną kreskę. */
class Drips {
  private readonly list: (Drip & { wait: number; fall: number; pace: number })[];
  private readonly mesh: InstancedMesh;
  private readonly splash: { p: Vector3; v: Vector3; floor: number; alive: boolean }[];
  private readonly points: Points<BufferGeometry, PointsMaterial>;
  private nextDroplet = 0;
  private readonly m = new Matrix4();

  constructor(scene: Scene, drips: Drip[]) {
    this.list = drips.map((d) => ({ ...d, wait: between(0, 5), fall: -1, pace: between(1.3, 5.5) }));
    const colour = skyColors().horizon;
    // ośmiościan o wysokości 1 i szerokości 1
    const ring = [[0.5, 0, 0], [0, 0, 0.5], [-0.5, 0, 0], [0, 0, -0.5]];
    const tris = ring.flatMap((p, i) => {
      const q = ring[(i + 1) % 4];
      return [p, [0, 0.8, 0], q, q, [0, -0.2, 0], p];
    });
    this.mesh = swarmMesh(scene, triangles(tris), new MeshBasicMaterial({ color: colour, transparent: true, opacity: 0.62, depthWrite: false, side: DoubleSide }), 40);
    this.splash = Array.from({ length: 72 }, () => ({ p: new Vector3(0, -50, 0), v: new Vector3(), floor: 0, alive: false }));
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new BufferAttribute(new Float32Array(72 * 3).fill(-50), 3));
    this.points = new Points(geometry, new PointsMaterial({ color: colour, size: 0.011, transparent: true, opacity: 0.75, depthWrite: false }));
    this.points.name = 'zycie';
    this.points.frustumCulled = false;
    scene.add(this.points);
  }

  update(eye: Vector3, delta: number): void {
    let n = 0;
    for (const d of this.list) {
      if (Math.hypot(d.x - eye.x, d.z - eye.z) > DRIP_RANGE) continue;
      const size = 0.007;
      if (d.fall < 0) {
        d.wait -= delta;
        if (d.wait > 0) {
          // tuż przed oderwaniem kropla rośnie pod okapem
          const grown = Math.max(0, 1 - d.wait / 0.7);
          if (grown > 0 && n < 40) this.mesh.setMatrixAt(n++, this.m.makeScale(size * grown, size * 1.6 * grown, size * grown).setPosition(d.x, d.top, d.z));
          continue;
        }
        d.fall = 0;
      }
      d.fall += delta;
      const y = d.top - 0.5 * GRAVITY * d.fall * d.fall;
      if (y <= d.y) {
        if (d.water) addRing(d.x, d.z, between(0.6, 0.9));
        this.burst(d);
        d.fall = -1;
        d.wait = d.pace * between(0.6, 1.5);
      } else if (n < 40) {
        const streak = Math.max(size * 1.6, GRAVITY * d.fall * 0.016); // droga w jednej klatce filmu, 1/60 s
        this.mesh.setMatrixAt(n++, this.m.makeScale(size * 0.8, streak, size * 0.8).setPosition(d.x, y, d.z));
      }
    }
    this.mesh.count = n;
    this.mesh.instanceMatrix.needsUpdate = true;

    const position = this.points.geometry.getAttribute('position') as BufferAttribute;
    this.splash.forEach((s, i) => {
      if (!s.alive) return;
      s.v.y -= GRAVITY * delta;
      s.p.addScaledVector(s.v, delta);
      if (s.p.y < s.floor) {
        s.alive = false;
        s.p.y = -50;
      }
      position.setXYZ(i, s.p.x, s.p.y, s.p.z);
    });
    position.needsUpdate = true;
  }

  private burst(d: Drip): void {
    for (let i = 0; i < 6; i++) {
      const s = this.splash[this.nextDroplet];
      this.nextDroplet = (this.nextDroplet + 1) % this.splash.length;
      const a = between(0, 2 * Math.PI), out = between(0.15, 0.5);
      s.p.set(d.x, d.y + 0.005, d.z);
      s.v.set(Math.cos(a) * out, between(0.6, d.water ? 1.5 : 1.0), Math.sin(a) * out);
      s.floor = d.y;
      s.alive = true;
    }
  }
}

// --- Nartniki -----------------------------------------------------------------------------

type Strider = { x: number; z: number; y: number; heading: number; aim: number; speed: number; wait: number; size: number };
const STRIDER_RANGE = 12;
const SHY = 1.3; // m od stóp gracza

/** Stoi na wodzie, co chwilę odbija się i ślizga. Ucieka, gdy ktoś podejdzie. Nigdy nie wychodzi na brzeg. */
class Striders {
  private readonly list: Strider[] = [];
  private readonly mesh: InstancedMesh;
  private readonly water: WaterMap;
  private sinceRing = 0;
  private readonly m = new Matrix4();
  private readonly q = new Quaternion();
  private readonly p = new Vector3();
  private readonly s = new Vector3();

  constructor(scene: Scene, { puddles, water }: Surroundings) {
    this.water = water;
    for (const { y, area, points } of puddles) {
      // na małych kałużach zwykle nikogo, na średniej jeden, na największej trzy: nartnik ma być odkryciem, nie tłumem
      const count = area > 6 ? 3 : area > 2.5 ? 2 : area > 1 ? 1 : 0;
      for (let i = 0; i < count; i++) {
        const [px, pz] = points[i % points.length];
        const x = px + between(-0.2, 0.2), z = pz + between(-0.2, 0.2);
        const [sx, sz] = this.wet(x, z) ? [x, z] : [px, pz];
        const heading = between(0, 2 * Math.PI);
        if (this.wet(sx, sz)) this.list.push({ x: sx, z: sz, y, heading, aim: heading, speed: 0, wait: between(0, 2), size: between(0.6, 0.95) });
      }
    }
    // stałe barwy bez światła: nogi jaśniejsze od ciemnej wody, ale ciemniejsze od odbicia nieba, a na grzbiecie jasny błysk
    const material = new MeshBasicMaterial({ vertexColors: true, side: DoubleSide });
    this.mesh = swarmMesh(scene, striderGeometry(), material, 48);
  }

  /** Czy tu jest woda? Zapas od brzegu, żeby nogi nie weszły na piasek. */
  private wet(x: number, z: number): boolean {
    const { width, height, level } = this.water;
    const col = Math.floor((x / 120 + 0.5) * width), row = Math.floor((z / 90 + 0.5) * height);
    return col >= 0 && row >= 0 && col < width && row < height && level[row * width + col] > 134;
  }

  update(eye: Vector3, delta: number): void {
    this.sinceRing += delta;
    let n = 0;
    for (const s of this.list) {
      const dx = s.x - eye.x, dz = s.z - eye.z, d = Math.hypot(dx, dz);
      if (d > STRIDER_RANGE || n >= 48) continue;
      const scared = d < SHY;
      s.wait -= delta * (scared ? 5 : 1);
      if (s.wait <= 0) this.push(s, scared ? Math.atan2(dx, dz) : null, d);
      s.heading += Math.atan2(Math.sin(s.aim - s.heading), Math.cos(s.aim - s.heading)) * (1 - Math.exp(-14 * delta));
      s.speed *= Math.exp(-3.2 * delta);
      const nx = s.x + Math.sin(s.aim) * s.speed * delta, nz = s.z + Math.cos(s.aim) * s.speed * delta;
      if (this.wet(nx, nz)) [s.x, s.z] = [nx, nz];
      else s.speed = 0;
      this.p.set(s.x, s.y + 0.002, s.z);
      this.mesh.setMatrixAt(n++, this.m.compose(this.p, this.q.setFromAxisAngle(UP, s.heading), this.s.setScalar(s.size)));
    }
    this.mesh.count = n;
    this.mesh.instanceMatrix.needsUpdate = true;
  }

  /** Jedno odbicie. Kierunek próbujemy kilka razy, aż przed nosem będzie woda. */
  private push(s: Strider, away: number | null, distance: number): void {
    s.wait = between(0.35, 2.6);
    const speed = away === null ? between(0.25, 0.75) : between(0.8, 1.3);
    const reach = speed / 3.2; // tyle przejedzie do zatrzymania
    for (let i = 0; i < 8; i++) {
      const aim = (away ?? s.heading) + between(-0.5, 0.5) * (1 + i);
      if (![0.4, 1].every((k) => this.wet(s.x + Math.sin(aim) * reach * k, s.z + Math.cos(aim) * reach * k))) continue;
      s.aim = aim;
      s.speed = speed;
      if (this.sinceRing > 0.25 && distance < 7) {
        this.sinceRing = 0;
        addRing(s.x, s.z, away === null ? 0.28 : 0.45);
      }
      return;
    }
  }
}

/** Ciało 2,4 cm wzdłuż Z, cztery długie nogi na boki i dwie krótkie z przodu. Wielkością zbliżony do prawdziwego. */
function striderGeometry(): BufferGeometry {
  const t: number[][] = [];
  const rod = (a: number[], b: number[], r: number): void => {
    const d = new Vector3(b[0] - a[0], b[1] - a[1], b[2] - a[2]).normalize();
    const u = new Vector3().crossVectors(d, UP).normalize().multiplyScalar(r), v = new Vector3().crossVectors(d, u).normalize().multiplyScalar(r);
    const at = (p: number[], k: number): number[] => {
      const c = Math.cos((k * 2 * Math.PI) / 3), s = Math.sin((k * 2 * Math.PI) / 3);
      return [p[0] + u.x * c + v.x * s, p[1] + u.y * c + v.y * s, p[2] + u.z * c + v.z * s];
    };
    for (let k = 0; k < 3; k++) t.push(at(a, k), at(b, k), at(b, k + 1), at(a, k), at(b, k + 1), at(a, k + 1));
  };
  const h = 0.009, ring = [[0.0036, h, 0.002], [0, h + 0.0032, 0.002], [-0.0036, h, 0.002], [0, h - 0.0016, 0.002]];
  ring.forEach((p, i) => t.push(p, ring[(i + 1) % 4], [0, h, 0.013], ring[(i + 1) % 4], p, [0, h + 0.001, -0.012]));
  for (const side of [-1, 1]) {
    for (const [knee, foot, r] of [[[0.016, 0.014, 0.012], [0.034, 0, 0.026], 0.0019], [[0.015, 0.013, -0.010], [0.029, 0, -0.030], 0.0019],
      [[0.005, 0.008, 0.016], [0.007, 0, 0.022], 0.0014]] as [number[], number[], number][]) {
      const k = [knee[0] * side, knee[1], knee[2]];
      rod([0.0015 * side, h, knee[2] * 0.3], k, r);
      rod(k, [foot[0] * side, foot[1], foot[2]], r * 0.7);
    }
  }
  const geometry = triangles(t);
  const body = ring.length * 6; // pierwsze trójkąty to tułów
  const colours = t.flatMap((p, i) => (i >= body ? [0.040, 0.030, 0.019] : p[1] > h + 0.002 ? [0.13, 0.105, 0.075] : [0.036, 0.027, 0.017]));
  geometry.setAttribute('color', new BufferAttribute(new Float32Array(colours), 3));
  return geometry;
}

// --- Muszki -------------------------------------------------------------------------------

const SWARMS = 6;
const SWARM_RANGE = 15;

/** Roje tańczą nad wodą. Tor każdej muszki liczy karta graficzna, tu decydujemy tylko, gdzie są roje i kto je spłoszył. */
class Midges {
  private readonly spots: Vector3[] = [];
  private readonly slots: { spot: Vector3 | null; scatter: number }[] = Array.from({ length: SWARMS }, () => ({ spot: null, scatter: 0 }));
  private readonly uniforms;
  private readonly renderer: WebGLRenderer;
  private readonly size = new Vector2();

  constructor(scene: Scene, renderer: WebGLRenderer, { puddles, collision }: Surroundings, lowPower: boolean) {
    this.renderer = renderer;
    const low = new Vector3(), high = new Vector3();
    for (const { y, area, points } of [...puddles].sort((a, b) => b.area - a.area)) {
      const [x, z] = points[0];
      if (area < 0.5 || this.spots.some((s) => Math.hypot(s.x - x, s.z - z) < 6.5)) continue;
      if (collision.blocked(low.set(x, y + 0.3, z), high.set(x, y + 2.1, z))) continue; // np. kładka nad kałużą
      this.spots.push(new Vector3(x, y + 1.25 + 0.35 * Math.abs(Math.sin(x * 12.9 + z)), z));
    }
    const each = lowPower ? 40 : 80;
    const seed = new Float32Array(SWARMS * each * 4), slot = new Float32Array(SWARMS * each);
    for (let i = 0; i < slot.length; i++) {
      slot[i] = Math.floor(i / each);
      for (let k = 0; k < 4; k++) seed[i * 4 + k] = Math.random();
    }
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new BufferAttribute(new Float32Array(slot.length * 3), 3));
    geometry.setAttribute('seed', new BufferAttribute(seed, 4));
    geometry.setAttribute('slot', new BufferAttribute(slot, 1));
    this.uniforms = UniformsUtils.merge([UniformsLib.fog, {
      uTime: { value: 0 }, uHeight: { value: 1 }, uPale: { value: skyColors().horizon.multiplyScalar(0.42) },
      uSwarm: { value: Array.from({ length: SWARMS }, () => new Vector3()) },
      uState: { value: Array.from({ length: SWARMS }, () => new Vector2()) }, // spłoszenie, widoczność
    }]);
    const points = new Points(geometry, new ShaderMaterial({ uniforms: this.uniforms, vertexShader: MIDGE_VERTEX, fragmentShader: MIDGE_FRAGMENT, transparent: true, depthWrite: false, fog: true }));
    points.name = 'zycie';
    points.frustumCulled = false;
    scene.add(points);
  }

  update(eye: Vector3, delta: number): void {
    const { uTime, uHeight, uSwarm, uState } = this.uniforms;
    uTime.value += delta;
    uHeight.value = this.renderer.getDrawingBufferSize(this.size).y;
    const distance = (s: Vector3): number => Math.hypot(s.x - eye.x, s.z - eye.z);
    this.slots.forEach((slot, i) => {
      if (slot.spot && distance(slot.spot) > SWARM_RANGE) slot.spot = null;
      if (!slot.spot) {
        slot.spot = this.spots.find((s) => distance(s) < SWARM_RANGE && !this.slots.some((o) => o.spot === s)) ?? null;
        slot.scatter = 0;
      }
      if (!slot.spot) return void uState.value[i].set(0, 0);
      const d = distance(slot.spot);
      // rozpierzchają się szybko, a zbierają z powrotem przez kilka sekund
      const wanted = d < 1.5 ? 1 : 0;
      slot.scatter += (wanted - slot.scatter) * (1 - Math.exp(-delta * (wanted ? 3.5 : 0.5)));
      uSwarm.value[i].copy(slot.spot);
      uState.value[i].set(slot.scatter, 1 - Math.max(0, d - SWARM_RANGE + 4) / 4);
    });
  }
}

const MIDGE_VERTEX = /* glsl */ `
  uniform float uTime, uHeight;
  uniform vec3 uSwarm[${SWARMS}];
  uniform vec2 uState[${SWARMS}];
  attribute vec4 seed;
  attribute float slot;
  varying float vAlpha;
  varying float vPale;
  varying vec2 vTurn;
  #include <fog_pars_vertex>
  void main() {
    int i = int(slot + 0.5);
    vec4 a = seed * 6.2831;
    float t = uTime * (0.8 + 0.5 * seed.w);
    // wolne krążenie całego roju, pętle każdej muszki i szybkie szarpnięcia w bok
    vec3 p = vec3(sin(t * 1.9 + a.x) + 0.6 * sin(t * 3.7 + a.y), sin(t * 1.3 + a.y) + 0.7 * sin(t * 4.3 + a.z), cos(t * 1.6 + a.z) + 0.6 * sin(t * 3.1 + a.w));
    p *= vec3(0.11, 0.17, 0.11) * (0.4 + 0.8 * seed.x);
    p += 0.018 * sin(uTime * vec3(23.0, 19.0, 27.0) + a.yzx * 3.0);
    p += vec3(sin(uTime * 0.31 + slot), 0.5 * sin(uTime * 0.43 + slot * 2.0), cos(uTime * 0.27 + slot)) * 0.16;
    vec3 flee = normalize(vec3(seed.x - 0.5, 0.15 + 0.5 * seed.y, seed.z - 0.5));
    p += flee * uState[i].x * (0.6 + 1.1 * seed.w);
    vec4 mvPosition = viewMatrix * vec4(uSwarm[i] + p, 1.0);
    gl_Position = projectionMatrix * mvPosition;
    float size = 0.0072 * (0.7 + 0.6 * seed.y) * projectionMatrix[1][1] * uHeight * 0.5 / max(-mvPosition.z, 0.1);
    gl_PointSize = clamp(size * 1.5, 2.5, 18.0);
    // skrzydełka łapią światło: na tle ciemnej skały widać jasne iskierki, na tle nieba ciemne kropki
    vPale = smoothstep(0.55, 1.05, sin(uTime * (2.0 + 3.0 * seed.z) + a.w) * 0.5 + seed.z);
    float turn = a.x + sin(uTime * 2.3 + a.y) * 1.4;
    vTurn = vec2(cos(turn), sin(turn));
    vAlpha = uState[i].y * min(1.0, 0.25 + 0.75 * size / 2.0);    // daleka muszka jest mniejsza niż piksel, więc blednie
    if (uState[i].y <= 0.0) gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    #include <fog_vertex>
  }`;
const MIDGE_FRAGMENT = /* glsl */ `
  uniform vec3 uPale;
  varying float vAlpha;
  varying float vPale;
  varying vec2 vTurn;
  #include <common>
  #include <fog_pars_fragment>
  void main() {
    // podłużne ciałko w losowym kierunku, rozmyte lotem; kółko wyglądało jak pyłek albo śnieg
    vec2 q = gl_PointCoord - 0.5;
    q = vec2(q.x * vTurn.x + q.y * vTurn.y, q.y * vTurn.x - q.x * vTurn.y);
    float d = length(q * vec2(1.0, 2.3)) * 2.0;
    gl_FragColor = vec4(mix(vec3(0.020, 0.017, 0.013), uPale, vPale), vAlpha * 0.9 * smoothstep(1.0, 0.45, d));
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
    #include <fog_fragment>
  }`;

// --- Igły i liście ------------------------------------------------------------------------

type Flake = { p: Vector3; spin: Vector3; angle: number; phase: number; floor: number; water: boolean; life: number; speed: number; state: 'free' | 'air' | 'down' };

/** Co chwilę przed graczem spada igła albo liść. Na wodzie zostaje i pływa, na ziemi po chwili znika. */
class Falling {
  private readonly kinds: { leafy: boolean; mesh: InstancedMesh; flakes: Flake[] }[];
  private readonly around: Surroundings;
  private readonly every: number;
  private wait = 0;
  private time = 0;
  private readonly m = new Matrix4();
  private readonly q = new Quaternion();
  private readonly s = new Vector3();

  constructor(scene: Scene, around: Surroundings, lowPower: boolean) {
    this.around = around;
    this.every = lowPower ? 1.2 : 0.7;
    const make = (leafy: boolean, geometry: BufferGeometry, colours: [number, number, number][]): Falling['kinds'][number] => {
      const material = new MeshStandardMaterial({ roughness: 0.8, side: DoubleSide });
      patchLight(material, false);
      const mesh = swarmMesh(scene, geometry, material, 20);
      for (let i = 0; i < 20; i++) mesh.setColorAt(i, new Color(...colours[i % colours.length]));
      const flakes = Array.from({ length: 20 }, (): Flake => ({
        p: new Vector3(), spin: new Vector3(1, 0, 0), angle: 0, phase: 0, floor: 0, water: false, life: 0, speed: 1, state: 'free',
      }));
      return { leafy, mesh, flakes };
    };
    this.kinds = [
      make(false, needleGeometry(), [[0.20, 0.11, 0.04], [0.14, 0.10, 0.04], [0.09, 0.11, 0.03]]),
      make(true, leafGeometry(), [[0.34, 0.24, 0.05], [0.24, 0.13, 0.04], [0.16, 0.19, 0.05]]),
    ];
  }

  update(eye: Vector3, delta: number, ahead: Vector3): void {
    this.time += delta;
    this.wait -= delta;
    if (this.wait <= 0) {
      this.wait = this.every * between(0.5, 1.6);
      this.drop(eye, ahead);
    }
    for (const { leafy, mesh, flakes } of this.kinds) {
      flakes.forEach((f, i) => {
        if (f.state === 'free') return;
        let size = 1;
        if (f.state === 'air') {
          // liść kołysze się szeroko, igła prawie prosto wiruje w dół
          const sway = leafy ? 0.55 : 0.12;
          f.phase += delta * (leafy ? 2.6 : 4);
          f.p.x += Math.cos(f.phase) * sway * delta;
          f.p.z += Math.sin(f.phase * 0.7) * sway * delta;
          f.p.y -= f.speed * (leafy ? 0.65 + 0.35 * Math.abs(Math.sin(f.phase)) : 1) * delta;
          f.angle += delta * (leafy ? 2.2 : 5);
          this.q.setFromAxisAngle(f.spin, f.angle);
          if (f.p.y <= f.floor) this.land(f);
        }
        if (f.state === 'down') {
          f.life -= delta;
          size = Math.min(1, f.life / 1.5);
          if (f.water) f.p.x += 0.006 * Math.sin(this.time * 0.4 + f.phase) * delta; // leniwy dryf
          this.q.setFromAxisAngle(UP, f.angle + (f.water ? 0.1 * Math.sin(this.time * 0.5 + f.phase) : 0));
          if (f.life <= 0) {
            f.state = 'free';
            size = 0;
          }
        }
        mesh.setMatrixAt(i, this.m.compose(f.p, this.q, this.s.setScalar(size)));
      });
      mesh.instanceMatrix.needsUpdate = true;
    }
  }

  private drop(eye: Vector3, ahead: Vector3): void {
    // wiatr roznosi je daleko, więc spadają też do przejść bez drzew. Liści jest więcej, bo cienkie igły łatwo przeoczyć
    const leafy = Math.random() < 0.6;
    const f = this.kinds.find((k) => k.leafy === leafy)!.flakes.find((o) => o.state === 'free');
    if (!f) return;
    const heading = Math.atan2(ahead.z, ahead.x) + between(-0.6, 0.6) * (Math.random() < 0.75 ? 1 : 5), out = between(1.5, 7);
    const x = eye.x + Math.cos(heading) * out, z = eye.z + Math.sin(heading) * out;
    const top = eye.y + between(1.0, 3);
    const floor = this.around.collision.floorBelow(x, top, z, 12);
    if (floor === null || floor > eye.y - 0.5) return; // wierzch skały albo ściana
    f.p.set(x, top, z);
    f.floor = floor + 0.012;
    f.speed = leafy ? between(0.55, 0.85) : between(0.9, 1.3);
    f.phase = between(0, 6);
    f.spin.set(between(-1, 1), between(-0.4, 0.4), between(-1, 1)).normalize();
    f.water = false;
    f.state = 'air';
  }

  private land(f: Flake): void {
    const { width, height, level } = this.around.water;
    const k = Math.floor((f.p.z / 90 + 0.5) * height) * width + Math.floor((f.p.x / 120 + 0.5) * width);
    const puddle = level[k] > 130 ? nearest(this.around.puddles, f.p) : null;
    f.state = 'down';
    f.water = puddle !== null;
    f.life = f.water ? 25 : 6;
    f.p.y = puddle ? puddle.y + 0.003 : f.floor;
    if (puddle) addRing(f.p.x, f.p.z, 0.3);
  }
}

function nearest(puddles: Puddle[], p: Vector3): Puddle | null {
  let best: Puddle | null = null, least = 2;
  for (const puddle of puddles) for (const [x, z] of puddle.points) {
    const d = Math.hypot(x - p.x, z - p.z);
    if (d < least) [best, least] = [puddle, d];
  }
  return best;
}

/** Para igieł sosny złączona u nasady, 7 cm. */
function needleGeometry(): BufferGeometry {
  const w = 0.0026, t: number[][] = [];
  for (const s of [-1, 1]) {
    const tip = [0.035, 0.002, 0.007 * s];
    t.push([-0.035, 0, -w], [-0.035, 0, w], tip, [-0.035, w, 0], [-0.035, -w, 0], tip);
  }
  return triangles(t);
}

/** Listek brzozy, 5 cm, lekko złożony wzdłuż nerwu. */
function leafGeometry(): BufferGeometry {
  const t: number[][] = [];
  for (const s of [-1, 1]) {
    const edge = [[-0.022, 0, 0], [-0.012, 0.005, 0.014 * s], [0.006, 0.006, 0.012 * s], [0.028, 0.002, 0]];
    t.push(edge[0], edge[1], [-0.005, 0, 0], [-0.005, 0, 0], edge[1], edge[2], [-0.005, 0, 0], edge[2], edge[3]);
  }
  return triangles(t);
}
