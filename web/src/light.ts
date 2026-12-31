/**
 * Światło: nastroje, niebo jako źródło światła i odczyt światła wypalonego w Blenderze.
 *
 *   wypalone (skały, grunt)  zastępuje matową część światła nieba, bo wie, co zasłania niebo
 *   mapa otoczenia (niebo)   daje odbicia, a roślinom i kładce także światło matowe
 *   słońce                   na żywo, z cieniem
 */
import {
  BufferAttribute, ClampToEdgeWrapping, Color, DataTexture, DataUtils, HalfFloatType, LinearFilter, Mesh,
  MeshStandardMaterial, RGBAFormat, ShaderChunk, Vector3, type WebGLProgramParametersWithUniforms,
} from 'three';
import data from './moods.json';

export type MoodId = keyof typeof data.moods | 'dawne';
export type Mood = (typeof data.moods)[keyof typeof data.moods];

export const MOODS = data.moods;
export const SUN_DIRECTION = new Vector3(...(data.sunDirection as [number, number, number])).normalize();
export const GROUND = new Color(...(data.ground as [number, number, number]));
/** Kolejność przełączania. "dawne" to oświetlenie sprzed zmian, zostawione do porównań. */
export const MOOD_ORDER: readonly { id: MoodId; label: string }[] = [
  { id: 'pochmurno', label: MOODS.pochmurno.label },
  { id: 'slonce', label: MOODS.slonce.label },
  { id: 'dawne', label: 'Dawne światło' },
];

export const isMood = (id: string | null): id is MoodId => MOOD_ORDER.some((m) => m.id === id);

/** Kolory nieba przeskalowane tak, żeby biała, pozioma płaszczyzna miała jasność skyLevel. */
export function skyColors(mood: Mood): { horizon: Color; zenith: Color } {
  const horizon = new Color(...(mood.horizon as [number, number, number]));
  const zenith = new Color(...(mood.zenith as [number, number, number]));
  const share = 2 / (mood.power + 2); // całka z 2y * y^p po półkuli
  const level = horizon.clone().lerp(zenith, share);
  const scale = mood.skyLevel / (0.2126 * level.r + 0.7152 * level.g + 0.0722 * level.b);
  return { horizon: horizon.multiplyScalar(scale), zenith: zenith.multiplyScalar(scale) };
}

/** Wspólne dla wszystkich materiałów, więc zmiana nastroju to zmiana kilku liczb. */
const shared = {
  uMood: { value: 0 },                                   // 0 = pochmurno, 1 = słońce
  uFill: { value: 0 },                                   // dolewka w najgłębszym cieniu
  uGroundLight: { value: null as DataTexture | null },
};

export function setBakedMood(id: MoodId): void {
  shared.uMood.value = id === 'slonce' ? 1 : 0;
  shared.uFill.value = id === 'dawne' ? 0 : MOODS[id].fill;
}

/** Atrybuty z Blendera: rgb = pierwiastek ze światła / bakeMax, a = widoczność nieba (tylko w A). */
export const isBaked = (mesh: Mesh): boolean => '_swiatlo_a' in mesh.geometry.attributes && '_swiatlo_b' in mesh.geometry.attributes;

/**
 * Na ścianie odwróconej od słońca pojedyncze wypukłości z mapy normalnych łapały jeszcze promienie i
 * iskrzyły. Słońce wygasa więc według gładkiego kształtu skały, zanim ściana się odwróci.
 */
const SUN_INFO = 'getDirectionalLightInfo( directionalLight, directLight );';
const LIGHTS_BEGIN = ShaderChunk.lights_fragment_begin.replace(
  SUN_INFO, `${SUN_INFO}\n\t\tdirectLight.color *= smoothstep( 0.0, 0.15, dot( nonPerturbedNormal, directLight.direction ) );`,
);

/** Dokłada do materiału odczyt światła. Zachowuje wcześniejsze poprawki shadera. */
export function patchLight(material: MeshStandardMaterial, baked: boolean): void {
  const previous = material.onBeforeCompile.bind(material);
  const previousKey = material.customProgramCacheKey();
  material.customProgramCacheKey = () => `${previousKey}|swiatlo:${baked}`;
  material.onBeforeCompile = (shader: WebGLProgramParametersWithUniforms, renderer) => {
    previous(shader, renderer);
    Object.assign(shader.uniforms, shared);
    const head = baked ? '#define SWIATLO_WYPALONE\n' : '';
    shader.vertexShader = head + shader.vertexShader
      .replace('#include <common>', /* glsl */ `#include <common>
        uniform float uMood;
        varying vec4 vLight;
        varying vec3 vWorld;
        #ifdef SWIATLO_WYPALONE
          attribute vec4 _swiatlo_a;
          attribute vec4 _swiatlo_b;
        #endif`)
      .replace('#include <project_vertex>', /* glsl */ `#include <project_vertex>
        #ifdef SWIATLO_WYPALONE
          vLight = vec4(mix(_swiatlo_a.rgb, _swiatlo_b.rgb, uMood), _swiatlo_a.a); // widok nieba jest wspólny
        #else
          vLight = vec4(0.0);
        #endif
        vec4 lightWorld = vec4(transformed, 1.0);
        #ifdef USE_INSTANCING
          lightWorld = instanceMatrix * lightWorld;
        #endif
        vWorld = (modelMatrix * lightWorld).xyz;`);
    if (baked) shader.fragmentShader = shader.fragmentShader.replace('#include <lights_fragment_begin>', LIGHTS_BEGIN);
    shader.fragmentShader = head + shader.fragmentShader
      .replace('#include <common>', /* glsl */ `#include <common>
        uniform float uMood;
        uniform float uFill;
        uniform sampler2D uGroundLight;
        varying vec4 vLight;
        varying vec3 vWorld;`)
      .replace('#include <lights_fragment_maps>', /* glsl */ `#include <lights_fragment_maps>
        #ifdef USE_ENVMAP
        {
          float sky;
          #ifdef SWIATLO_WYPALONE
            // Blender zapisuje światło podzielone przez pi. Stosunek światła nieba dla szczegółowej
            // i gładkiej normalnej zostawia w cieniu widoczną fakturę; nie dodaje światła.
            vec3 grey = vec3(0.2126, 0.7152, 0.0722);
            float bumpy = dot(getIBLIrradiance(geometryNormal), grey);
            float smooth_ = dot(getIBLIrradiance(nonPerturbedNormal), grey);
            irradiance = (vLight.rgb * vLight.rgb * ${data.bakeMax.toFixed(4)} + uFill) * PI
              * clamp(bumpy / max(smooth_, 1e-3), 0.5, 1.6);
            sky = vLight.a;
          #else
            // rośliny, kładka i drobiazgi: tyle światła, ile ma grunt pod nimi, a wyżej coraz więcej nieba
            vec4 below = texture2D(uGroundLight, vWorld.xz / vec2(120.0, 90.0) + 0.5);
            float open = smoothstep(0.0, 7.0, vWorld.y - below.b);
            irradiance *= mix(mix(below.r, below.g, uMood), 1.0, open);
            sky = mix(below.a, 1.0, open);
          #endif
          radiance *= sky;
        }
        #endif`);
  };
  material.needsUpdate = true;
}

/**
 * Mała mapa światła przy ziemi, zrobiona z wypalonych wierzchołków gruntu (siatka 161 x 121).
 * r, g = jasność względem otwartego nieba w obu nastrojach, b = wysokość gruntu, a = widoczność nieba.
 */
export function useGroundLight(ground: Mesh | undefined): void {
  const W = 161, H = 121;
  const pixels = new Float32Array(W * H * 4);
  for (let i = 0; i < W * H; i++) pixels.set([1, 1, 0, 1], i * 4); // bez wypalenia: wszędzie otwarte niebo
  if (ground && isBaked(ground)) {
    const a = ground.geometry.getAttribute('_swiatlo_a') as BufferAttribute;
    const b = ground.geometry.getAttribute('_swiatlo_b') as BufferAttribute;
    const position = ground.geometry.getAttribute('position');
    const p = new Vector3();
    const light = (v: BufferAttribute, i: number, level: number): number =>
      ((0.2126 * v.getX(i) ** 2 + 0.7152 * v.getY(i) ** 2 + 0.0722 * v.getZ(i) ** 2) * data.bakeMax) / level;
    for (let i = 0; i < position.count; i++) {
      p.fromBufferAttribute(position, i).applyMatrix4(ground.matrixWorld);
      const col = Math.round((p.x / 120 + 0.5) * (W - 1));
      const row = Math.round((p.z / 90 + 0.5) * (H - 1));
      if (col < 0 || row < 0 || col >= W || row >= H) continue;
      pixels.set([
        light(a, i, MOODS.pochmurno.skyLevel), light(b, i, MOODS.slonce.skyLevel), p.y, a.getW(i),
      ], (row * W + col) * 4);
    }
  }
  // połówkowa precyzja: jej wygładzanie działa także na telefonach
  const texture = new DataTexture(Uint16Array.from(pixels, DataUtils.toHalfFloat), W, H, RGBAFormat, HalfFloatType);
  texture.magFilter = texture.minFilter = LinearFilter;
  texture.wrapS = texture.wrapT = ClampToEdgeWrapping;
  texture.needsUpdate = true;
  shared.uGroundLight.value = texture;
}
