/**
 * Rama dioramy: dąb w skali 1 cm = 1 m, wilgotna stopa z mchem i ślady ołówka stolarza.
 *
 * Słoje są liczone w shaderze jak w prawdziwej desce: pień to walce wokół osi, która biegnie wzdłuż deski i lekko
 * faluje, a lico przecina je prawie stycznie. Dlatego rysunek zgadza się na ścianie, na krawędzi i na wierzchu.
 * Kształt i wypalone światło pochodzą z blender/frame.py.
 */
import {
  BufferGeometry, CanvasTexture, Float32BufferAttribute, Mesh, MeshStandardMaterial, SRGBColorSpace, type WebGLProgramParametersWithUniforms,
} from 'three';
import type { CollisionWorld } from './collision.ts';
import { patchLight } from './light.ts';

/** Połowa planszy, czyli wewnętrzna krawędź ramy. */
const HALF_X = 60, HALF_Z = 45;

/** Wywołać przed patchLight: stamtąd pochodzą vWorld i uGroundLight (b = wysokość gruntu). */
export function patchFrame(material: MeshStandardMaterial): void {
  material.customProgramCacheKey = () => 'dab';
  material.onBeforeCompile = (shader: WebGLProgramParametersWithUniforms) => {
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', /* glsl */ `#include <common>
        float oakHash(vec3 p) {
          p = fract(p * vec3(0.1031, 0.1030, 0.0973));
          p += dot(p, p.yxz + 33.33);
          return fract((p.x + p.y) * p.z);
        }
        float oakNoise(vec3 p) {
          vec3 i = floor(p), f = fract(p);
          f = f * f * (3.0 - 2.0 * f);
          return mix(
            mix(mix(oakHash(i), oakHash(i + vec3(1, 0, 0)), f.x), mix(oakHash(i + vec3(0, 1, 0)), oakHash(i + vec3(1, 1, 0)), f.x), f.y),
            mix(mix(oakHash(i + vec3(0, 0, 1)), oakHash(i + vec3(1, 0, 1)), f.x), mix(oakHash(i + vec3(0, 1, 1)), oakHash(i + 1.0), f.x), f.y), f.z);
        }
        float oakHeight = 0.0;

        /** rgb = barwa, a = szorstkość. */
        vec4 oak() {
          // która deska: na uciosie (45 stopni) spotykają się dwie
          vec2 out_ = abs(vWorld.xz) - vec2(${HALF_X.toFixed(1)}, ${HALF_Z.toFixed(1)});
          bool side = out_.x > out_.y;
          float board = side ? (vWorld.x > 0.0 ? 1.0 : 3.0) : (vWorld.z > 0.0 ? 2.0 : 0.0);
          // q.x wzdłuż włókien, q.y w głąb deski, q.z w górę
          vec3 q = vec3((side ? vWorld.z : vWorld.x) + board * 71.3, max(out_.x, out_.y), vWorld.y);

          // słoje roczne: 3,4 mm, jasne drewno późne i ciemniejszy, porowaty pas wczesnego
          vec2 pith = vec2(5.0, 4.2 + sin(board * 2.1) * 1.2)
            + (vec2(oakNoise(vec3(q.x * 0.035, 1.7, board)), oakNoise(vec3(q.x * 0.03, 9.2, board))) - 0.5) * 7.0;
          float r = length((q.yz - pith) * vec2(1.0, 0.8)) + (oakNoise(vec3(q.x * 0.12, q.yz * 0.5)) - 0.5) * 0.7
            + (oakNoise(vec3(q.x * 0.6, q.yz * 2.5)) - 0.5) * 0.08;
          float ring = r / 0.34, f = fract(ring), blurred = fwidth(ring);
          float early = smoothstep(0.0, 0.12, f) * (1.0 - smoothstep(0.15, 0.85, f));
          early = mix(early, 0.33, clamp(blurred * 1.4, 0.0, 1.0)); // daleko słój jest węższy od piksela

          float fibre = oakNoise(vec3(q.x * 0.9, q.yz * 9.0)) * 0.6 + oakNoise(vec3(q.x * 0.35, q.yz * 3.0)) * 0.4;
          float pore = 0.0;
          // pory: kreski ok. 0,2 x 6 mm, czyli z bliska rowki na szerokość palca
          float close = 1.0 - clamp((fwidth(q.y) + fwidth(q.z)) * 42.0, 0.0, 1.0);
          if (close > 0.0) pore = smoothstep(0.62, 0.78, oakNoise(vec3(q.x * 1.6, q.yz * 42.0))) * (0.2 + early) * close;

          vec3 colour = mix(vec3(0.72, 0.47, 0.25), vec3(0.40, 0.215, 0.09), early * 0.85);
          colour *= 0.72 + 0.52 * fibre;
          colour *= 0.92 + 0.16 * oakNoise(vec3(q.x * 0.05, q.yz * 0.25));
          colour = mix(colour, vec3(0.17, 0.095, 0.05), pore * 0.6);
          oakHeight = fibre * 0.004 - pore * 0.02 - early * 0.006 * (1.0 - clamp(blurred, 0.0, 1.0));

          // ucios: szczelina 0,3 mm
          float joint = abs(out_.x - out_.y) * 0.7071;
          colour = mix(colour, vec3(0.05, 0.03, 0.02), 0.85 * (1.0 - smoothstep(0.015, 0.04 + fwidth(joint), joint)));

          // stopa: wilgoć podciąga od ściółki, nad nią glony, a mech trzyma się kępami tam, gdzie jest najmokrzej
          float roughness_ = mix(0.52, 0.8, pore);
          float above = vWorld.y - texture2D(uGroundLight, clamp(vWorld.xz / vec2(120.0, 90.0) + 0.5, 0.004, 0.996)).b;
          if (above < 2.2 && max(out_.x, out_.y) < 0.5) {
            float ragged = oakNoise(vec3(q.x * 0.45, q.yz * 0.4)) * 0.8 + oakNoise(vec3(q.x * 2.3, q.yz * 0.9)) * 0.45;
            float wet = oakNoise(vec3(q.x * 0.13, 4.0, board)); // jedne miejsca suche, inne zarośnięte
            float damp = 1.0 - smoothstep(0.1, 1.0, above - ragged * (0.4 + 0.7 * wet));
            float algae = (1.0 - smoothstep(0.0, 0.75, above - ragged * 0.5 * wet)) * smoothstep(0.35, 0.7, oakNoise(vec3(q.x * 0.8, q.yz * 3.0)));
            float tuft = oakNoise(q * 24.0);
            float moss = smoothstep(-0.06, 0.06, 1.1 * (ragged - 0.42) * smoothstep(0.3, 0.75, wet) - above + 0.1 * tuft);
            colour *= mix(vec3(1.0), vec3(0.5, 0.46, 0.42), damp * 0.85);
            colour = mix(colour, vec3(0.13, 0.16, 0.05), algae * 0.6);
            colour = mix(colour, vec3(0.10, 0.15, 0.03) * (0.6 + 0.8 * tuft), moss * 0.95);
            oakHeight += moss * tuft * 0.03;
            roughness_ = mix(roughness_, 0.95, max(moss, algae * 0.6));
          }
          return vec4(colour, roughness_);
        }`)
      .replace('#include <color_fragment>', '#include <color_fragment>\nvec4 wood = oak();\ndiffuseColor.rgb = wood.rgb;')
      .replace('#include <roughnessmap_fragment>', 'float roughnessFactor = wood.a;')
      .replace('#include <normal_fragment_maps>', /* glsl */ `{
          // nierówność z wysokości policzonej wyżej, jak bumpmap w three.js
          vec3 dx = dFdx(-vViewPosition), dy = dFdy(-vViewPosition);
          vec3 r1 = cross(dy, normal), r2 = cross(normal, dx);
          float det = dot(dx, r1);
          vec3 slope = sign(det) * (dFdx(oakHeight) * r1 + dFdy(oakHeight) * r2);
          normal = normalize(abs(det) * normal - slope * 0.7);
        }`);
  };
}

// --- Ślady ołówka -----------------------------------------------------------------------

/** Cyfry jednym lub dwoma pociągnięciami: punkty x, y w kratce 1 x 1, krzywa idzie gładko między nimi. */
const DIGITS: number[][][] = [
  [[0.5, 0, 0.15, 0.25, 0.1, 0.6, 0.35, 1, 0.7, 0.9, 0.85, 0.5, 0.75, 0.1, 0.45, 0.02]],
  [[0.25, 0.3, 0.6, 0, 0.55, 1]],
  [[0.1, 0.25, 0.4, 0, 0.8, 0.15, 0.75, 0.45, 0.1, 1], [0.1, 1, 0.9, 0.95]],
  [[0.1, 0.1, 0.6, 0, 0.85, 0.25, 0.4, 0.45], [0.4, 0.45, 0.9, 0.55, 0.8, 0.95, 0.1, 0.95]],
  [[0.6, 0, 0.1, 0.65], [0.1, 0.65, 0.9, 0.62], [0.65, 0.35, 0.6, 1]],
  [[0.85, 0, 0.25, 0.02], [0.25, 0.02, 0.15, 0.42], [0.15, 0.42, 0.6, 0.35, 0.9, 0.7, 0.6, 1, 0.1, 0.95]],
  [[0.75, 0, 0.25, 0.4, 0.12, 0.75, 0.4, 1, 0.8, 0.8, 0.7, 0.52, 0.2, 0.62]],
  [[0.1, 0.05, 0.9, 0], [0.9, 0, 0.4, 1], [0.3, 0.5, 0.75, 0.48]],
  [[0.75, 0.15, 0.4, -0.05, 0.15, 0.2, 0.8, 0.65, 0.7, 1, 0.3, 1, 0.15, 0.7, 0.75, 0.3, 0.75, 0.15]],
  [[0.8, 0.25, 0.4, 0.55, 0.12, 0.25, 0.45, 0, 0.8, 0.2, 0.7, 0.6, 0.45, 1]],
];
const TILE = 128, TILES = 12; // dziesięć cyfr i kreska
const TICK = 10;

function pencilAtlas(): CanvasTexture {
  const canvas = document.createElement('canvas');
  canvas.width = TILE * TILES;
  canvas.height = TILE;
  const g = canvas.getContext('2d')!;
  g.strokeStyle = 'rgba(48, 46, 50, 0.85)';
  g.lineWidth = 7;
  g.lineCap = g.lineJoin = 'round';
  const px = (tile: number, x: number): number => tile * TILE + 28 + x * 72;
  const py = (y: number): number => 14 + y * 100;
  [...DIGITS, [[0.5, -0.05, 0.52, 1.05]]].forEach((strokes, tile) => strokes.forEach((p) => {
    g.beginPath();
    g.moveTo(px(tile, p[0]), py(p[1]));
    for (let i = 2; i < p.length; i += 2) {
      const last = i + 2 >= p.length;
      const [x, y] = last ? [p[i], p[i + 1]] : [(p[i] + p[i + 2]) / 2, (p[i + 1] + p[i + 3]) / 2];
      g.quadraticCurveTo(px(tile, p[i]), py(p[i + 1]), px(tile, x), py(y));
    }
    g.stroke();
  }));
  // grafit zostaje na wypukłych włóknach, więc kreska jest poprzerywana wzdłuż słojów
  g.globalCompositeOperation = 'destination-out';
  let seed = 7;
  const random = (): number => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 2600; i++) {
    g.fillStyle = `rgba(0, 0, 0, ${random() * 0.7})`;
    g.fillRect(random() * canvas.width, random() * TILE, 6 + random() * 16, 1.5);
  }
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

/** Podziałka stolarza co 10 cm na wewnętrznej stronie ramy. Liczby to współrzędne mapy, więc mówią też, gdzie jesteśmy. */
export function pencilMarks(collision: CollisionWorld): Mesh {
  const position: number[] = [], normal: number[] = [], uv: number[] = [], index: number[] = [];
  // bok: kierunek w prawo, gdy patrzymy na ramę od środka, i kierunek na zewnątrz
  for (const [rx, rz, ox, oz] of [[1, 0, 0, -1], [0, 1, 1, 0], [-1, 0, 0, 1], [0, -1, -1, 0]]) {
    const [half, away] = rx ? [HALF_X, HALF_Z] : [HALF_Z, HALF_X];
    for (let value = 10; value < 2 * half; value += 10) {
      const s = (value - half) * (rx + rz);
      const at = (d: number, out: number): [number, number] => [rx * d + ox * (away + out), rz * d + oz * (away + out)];
      const [gx, gz] = at(s, -0.5);
      const top = (collision.floorBelow(gx, 6, gz) ?? 1) + 3.5 + 0.25 * Math.sin(value * 1.7 + away);
      const sign = (tile: number, x: number, y: number, w: number, h: number, tilt: number): void => {
        const n = position.length / 3;
        for (const [a, b] of [[-0.5, 0.5], [-0.5, -0.5], [0.5, -0.5], [0.5, 0.5]]) {
          const [px, pz] = at(s + x + a * w + tilt * b * h, -0.012);
          position.push(px, y + b * h, pz);
          normal.push(-ox, 0, -oz);
          uv.push((tile + a + 0.5) / TILES, b + 0.5);
        }
        index.push(n, n + 1, n + 2, n, n + 2, n + 3);
      };
      sign(TICK, 0, top, 0.7, 1.1, 0);
      const digits = String(value);
      [...digits].forEach((d, i) => {
        const wobble = Math.sin(value * 3.1 + i * 5.3 + away);
        sign(Number(d), (i - (digits.length - 1) / 2) * 0.58, top - 1.15 + wobble * 0.04, 0.85, 0.85, 0.08 + wobble * 0.06);
      });
    }
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new Float32BufferAttribute(position, 3));
  geometry.setAttribute('normal', new Float32BufferAttribute(normal, 3));
  geometry.setAttribute('uv', new Float32BufferAttribute(uv, 2));
  geometry.setIndex(index);
  const material = new MeshStandardMaterial({
    map: pencilAtlas(), transparent: true, depthWrite: false, roughness: 0.6, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2,
  });
  patchLight(material, false);
  const mesh = new Mesh(geometry, material);
  mesh.name = 'rama-olowek';
  mesh.receiveShadow = true;
  return mesh;
}
