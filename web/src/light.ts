/**
 * Światło: pochmurne niebo z lekką mgłą i odczyt światła wypalonego w Blenderze.
 *
 *   wypalone (skały, grunt)  zastępuje matową część światła nieba, bo wie, co zasłania niebo
 *   mapa otoczenia (niebo)   daje odbicia, a roślinom i kładce także światło matowe
 *   słońce                   słabe, na żywo, z cieniem
 */
import {
  BufferAttribute, ClampToEdgeWrapping, Color, DataTexture, DataUtils, HalfFloatType, LinearFilter, Mesh,
  MeshStandardMaterial, RGBAFormat, ShaderChunk, Vector3, type WebGLProgramParametersWithUniforms,
} from 'three';
import mood from './mood.json';

type Rgb = [number, number, number];
export const MOOD = mood;
export const SUN_DIRECTION = new Vector3(...(mood.sunDirection as Rgb)).normalize();
export const GROUND = new Color(...(mood.ground as Rgb));

/** Kolory nieba przeskalowane tak, żeby biała, pozioma płaszczyzna miała jasność skyLevel. */
export function skyColors(): { horizon: Color; zenith: Color } {
  const horizon = new Color(...(mood.horizon as Rgb));
  const zenith = new Color(...(mood.zenith as Rgb));
  const share = 2 / (mood.power + 2); // całka z 2y * y^p po półkuli
  const level = horizon.clone().lerp(zenith, share);
  const scale = mood.skyLevel / (0.2126 * level.r + 0.7152 * level.g + 0.0722 * level.b);
  return { horizon: horizon.multiplyScalar(scale), zenith: zenith.multiplyScalar(scale) };
}

/** Wspólne dla wszystkich materiałów. */
const shared = { uGroundLight: { value: null as DataTexture | null } };

/** Średni kolor skały widzianej w odbiciu tam, gdzie zasłania ona niebo (na oko, liniowo). */
const ROCK_REFLECTION = '0.17, 0.155, 0.125';

/** Atrybut z Blendera: rgb = pierwiastek ze światła / bakeMax, a = widoczność nieba. */
export const isBaked = (mesh: Mesh): boolean => '_swiatlo' in mesh.geometry.attributes;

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
        varying vec4 vLight;
        varying vec3 vWorld;
        varying vec3 vWorldNormal;
        #ifdef SWIATLO_WYPALONE
          attribute vec4 _swiatlo;
        #endif`)
      .replace('#include <project_vertex>', /* glsl */ `#include <project_vertex>
        #ifdef SWIATLO_WYPALONE
          vLight = _swiatlo;
        #else
          vLight = vec4(0.0);
        #endif
        vec4 lightWorld = vec4(transformed, 1.0);
        #ifdef USE_INSTANCING
          lightWorld = instanceMatrix * lightWorld;
        #endif
        vWorld = (modelMatrix * lightWorld).xyz;
        vWorldNormal = mat3(modelMatrix) * objectNormal;`);
    if (baked) shader.fragmentShader = shader.fragmentShader.replace('#include <lights_fragment_begin>', LIGHTS_BEGIN);
    shader.fragmentShader = head + shader.fragmentShader
      .replace('#include <common>', /* glsl */ `#include <common>
        uniform sampler2D uGroundLight;
        varying vec4 vLight;
        varying vec3 vWorld;
        varying vec3 vWorldNormal;`)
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
            irradiance = (vLight.rgb * vLight.rgb * ${mood.bakeMax.toFixed(4)} + ${mood.fill.toFixed(4)}) * PI
              * clamp(bumpy / max(smooth_, 1e-3), 0.4, 1.7);
            sky = vLight.a;
          #else
            // rośliny, kładka i drobiazgi: tyle światła, ile ma grunt pod nimi, a wyżej coraz więcej nieba
            vec4 below = texture2D(uGroundLight, vWorld.xz / vec2(120.0, 90.0) + 0.5);
            float open = smoothstep(0.0, 7.0, vWorld.y - below.b);
            irradiance *= mix(below.r, 1.0, open);
            sky = mix(below.a, 1.0, open);
          #endif
          #ifdef SWIATLO_WYPALONE
            // ile odbicia trafia w niebo, zależy od kąta i szorstkości; resztę zasłania skała, więc widać w niej skałę
            float seen = computeSpecularOcclusion(saturate(dot(geometryNormal, geometryViewDir)), sky, material.roughness);
            vec3 hidden = vec3(${ROCK_REFLECTION}) * vLight.rgb * vLight.rgb * ${mood.bakeMax.toFixed(4)};
            radiance = mix(hidden, radiance, seen);
          #else
            radiance *= sky;
          #endif
        }
        #endif`);
  };
  material.needsUpdate = true;
}

/**
 * Mała mapa światła przy ziemi, zrobiona z wypalonych wierzchołków gruntu (siatka 161 x 121).
 * r = jasność względem otwartego nieba, b = wysokość gruntu, a = widoczność nieba.
 */
export function useGroundLight(ground: Mesh): void {
  const W = 161, H = 121;
  const pixels = new Float32Array(W * H * 4);
  const count = new Uint16Array(W * H);
  const baked = ground.geometry.getAttribute('_swiatlo') as BufferAttribute;
  const position = ground.geometry.getAttribute('position');
  const p = new Vector3();
  // w przejściach siatka jest gęsta, więc na jeden piksel przypada wiele wierzchołków: bierzemy średnią
  for (let i = 0; i < position.count; i++) {
    p.fromBufferAttribute(position, i).applyMatrix4(ground.matrixWorld);
    const col = Math.round((p.x / 120 + 0.5) * (W - 1));
    const row = Math.round((p.z / 90 + 0.5) * (H - 1));
    if (col < 0 || row < 0 || col >= W || row >= H) continue;
    const light = 0.2126 * baked.getX(i) ** 2 + 0.7152 * baked.getY(i) ** 2 + 0.0722 * baked.getZ(i) ** 2;
    const k = row * W + col;
    [(light * mood.bakeMax) / mood.skyLevel + mood.fill, 0, p.y, baked.getW(i)].forEach((v, c) => (pixels[k * 4 + c] += v));
    count[k]++;
  }
  for (let k = 0; k < count.length; k++) for (let c = 0; c < 4 && count[k]; c++) pixels[k * 4 + c] /= count[k];
  // piksele bez wierzchołka (uproszczona, płaska siatka) dostają wartość od sąsiada
  for (let empty = true; empty; ) {
    empty = false;
    for (let k = 0; k < count.length; k++) {
      if (count[k]) continue;
      const from = [k - 1, k + 1, k - W, k + W].find((n) => count[n]);
      if (from === undefined) empty = true;
      else pixels.copyWithin(k * 4, from * 4, from * 4 + 4), (count[k] = 1);
    }
  }
  // połówkowa precyzja: jej wygładzanie działa także na telefonach
  const texture = new DataTexture(Uint16Array.from(pixels, DataUtils.toHalfFloat), W, H, RGBAFormat, HalfFloatType);
  texture.magFilter = texture.minFilter = LinearFilter;
  texture.wrapS = texture.wrapT = ClampToEdgeWrapping;
  texture.needsUpdate = true;
  shared.uGroundLight.value = texture;
}
