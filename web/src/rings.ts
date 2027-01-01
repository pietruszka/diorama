/** Kręgi na wodzie: po kropli albo po odbiciu się nartnika. Shader gruntu pochyla nimi taflę. */
import { Vector4 } from 'three';

const COUNT = 16;
const LIFETIME = 2.6; // s

/** uRings: x, z, chwila powstania, siła. */
export const RINGS = {
  uRings: { value: Array.from({ length: COUNT }, () => new Vector4(0, 0, -1e3, 0)) },
  uRingTime: { value: 0 },
};
let next = 0;

/** strength: 1 = duża kropla, 0,3 = nartnik. */
export function addRing(x: number, z: number, strength: number): void {
  RINGS.uRings.value[next].set(x, z, RINGS.uRingTime.value, strength);
  next = (next + 1) % COUNT;
}

export const RING_HEAD = /* glsl */ `
  uniform vec4 uRings[${COUNT}];
  uniform float uRingTime;
  vec2 gRing = vec2(0.0);
  /** Nachylenie tafli od wszystkich kręgów. pixel: ile metrów ma piksel; z daleka fale są za drobne i by migotały. */
  vec2 rings(vec2 p, float pixel) {
    vec2 slope = vec2(0.0);
    float visible = 1.0 - smoothstep(0.016, 0.045, pixel);
    if (visible <= 0.0) return slope;
    for (int i = 0; i < ${COUNT}; i++) {
      float age = uRingTime - uRings[i].z;
      if (age > ${LIFETIME.toFixed(1)}) continue;
      vec2 from = p - uRings[i].xy;
      float d = length(from), front = 0.02 + 0.27 * age, wide = 0.04 + 0.05 * age;
      float x = (d - front) / wide;
      if (abs(x) > 2.5) continue;
      float fade = exp(-1.5 * age) * (1.0 - age / ${LIFETIME.toFixed(1)});
      slope += from / max(d, 0.004) * sin((d - front) * 130.0 / (1.0 + 0.8 * age)) * exp(-x * x) * fade * uRings[i].w * 1.2;
    }
    return slope * visible;
  }
`;
