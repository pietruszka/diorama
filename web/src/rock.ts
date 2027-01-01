/**
 * Powierzchnia skał i gruntu: piaskowiec, wilgoć, glony, mech i kałuże.
 *
 * Tekstura jest rzutowana z trzech stron świata (triplanar) i mieszana według kierunku ściany, więc nie
 * rozciąga się pod okapami. Na telefonie wystarczają dwie najważniejsze strony (LEKKO).
 * Jedna maska wilgoci steruje naraz barwą, szorstkością i wypukłościami, tak jak w naturze.
 */
import {
  DataTexture, LinearFilter, LinearMipmapLinearFilter, MeshStandardMaterial, RepeatWrapping, RGBAFormat,
  type Texture, type WebGLProgramParametersWithUniforms,
} from 'three';
import { GROUND_DEPTH, MIRROR } from './reflections.ts';
import { RINGS, RING_HEAD } from './rings.ts';

/** Kafelek szumu liczony przy starcie (nic nie waży w pobieraniu). rg = nachylenie mchu, b = wysokość mchu, a = plamy. */
function makeNoise(round = false): DataTexture {
  const N = 256;
  let seed = 7;
  const random = (): number => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const layer = (cells: number): ((x: number, y: number) => number) => {
    const grid = Float32Array.from({ length: cells * cells }, random);
    return (x, y) => {
      const fx = (x / N) * cells, fy = (y / N) * cells;
      const ix = Math.floor(fx), iy = Math.floor(fy);
      const s = (t: number): number => t * t * (3 - 2 * t);
      const tx = s(fx - ix), ty = s(fy - iy);
      const at = (i: number, j: number): number => grid[((iy + j) % cells) * cells + ((ix + i) % cells)];
      return (at(0, 0) * (1 - tx) + at(1, 0) * tx) * (1 - ty) + (at(0, 1) * (1 - tx) + at(1, 1) * tx) * ty;
    };
  };
  /** Szum gradientowy: plamy są okrągławe. Zwykły (wyżej) ma kwadratowe plamy i na gruncie dawał prostokąty. */
  const roundLayer = (cells: number): ((x: number, y: number) => number) => {
    const angle = Float32Array.from({ length: cells * cells }, () => random() * Math.PI * 2);
    return (x, y) => {
      const fx = (x / N) * cells, fy = (y / N) * cells;
      const ix = Math.floor(fx), iy = Math.floor(fy);
      const s = (t: number): number => t * t * t * (t * (t * 6 - 15) + 10);
      const dot = (i: number, j: number): number => {
        const a = angle[((iy + j) % cells) * cells + ((ix + i) % cells)];
        return Math.cos(a) * (fx - ix - i) + Math.sin(a) * (fy - iy - j);
      };
      const tx = s(fx - ix), ty = s(fy - iy);
      return 0.5 + 0.9 * ((dot(0, 0) * (1 - tx) + dot(1, 0) * tx) * (1 - ty) + (dot(0, 1) * (1 - tx) + dot(1, 1) * tx) * ty);
    };
  };
  const sum = (cells: number[], gain: number): Float32Array => {
    const layers = cells.map(round ? roundLayer : layer);
    const out = new Float32Array(N * N);
    for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
      let v = 0, a = 1, total = 0;
      for (const f of layers) { v += f(x, y) * a; total += a; a *= gain; }
      out[y * N + x] = v / total;
    }
    return out;
  };
  const moss = sum([14, 32, 64, 128], 0.8); // poduszki i drobne listki
  const patches = sum([4, 8, 16, 32, 64], 0.55);
  const pixels = new Uint8Array(N * N * 4);
  const byte = (v: number): number => Math.max(0, Math.min(255, Math.round(v * 255)));
  for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
    const i = y * N + x;
    const dx = moss[y * N + ((x + 1) % N)] - moss[y * N + ((x + N - 1) % N)];
    const dy = moss[((y + 1) % N) * N + x] - moss[((y + N - 1) % N) * N + x];
    pixels.set([byte(0.5 - dx * 1.6), byte(0.5 - dy * 1.6), byte((moss[i] - 0.2) / 0.6), byte((patches[i] - 0.2) / 0.6)], i * 4);
  }
  const texture = new DataTexture(pixels, N, N, RGBAFormat);
  texture.wrapS = texture.wrapT = RepeatWrapping;
  texture.magFilter = LinearFilter;
  texture.minFilter = LinearMipmapLinearFilter;
  texture.generateMipmaps = true;
  texture.anisotropy = 4;
  texture.needsUpdate = true;
  return texture;
}

const NOISE = { uNoise: { value: makeNoise() } };
const GROUND_NOISE = { uNoise: { value: makeNoise(true) } };

const TRIPLANAR = /* glsl */ `
  uniform sampler2D uNoise;
  uniform sampler2D uRock;        // kolor
  uniform sampler2D uRockNormal;  // rg = normalna, b = wysokość
  float gWet, gMoss, gHeight;
  vec3 gNormal;                   // normalna w układzie świata

  vec3 triWeights(vec3 n) {
    vec3 w = max(abs(n) - 0.2, 0.0);
    #ifdef LEKKO
      w = max(w - min(w.x, min(w.y, w.z)), 0.0);   // najsłabsza strona odpada, wagi nadal są ciągłe
    #endif
    return w / (w.x + w.y + w.z);
  }
  // pochodne liczone przed wyborem strony: inaczej na granicach pojawiają się jednopikselowe linie
  vec4 tri(sampler2D t, vec3 p, vec3 w) {
    vec3 dx = dFdx(p), dy = dFdy(p);
    vec4 c = vec4(0.0);
    if (w.x > 0.0) c += textureGrad(t, p.zy, dx.zy, dy.zy) * w.x;
    if (w.y > 0.0) c += textureGrad(t, p.xz, dx.xz, dy.xz) * w.y;
    if (w.z > 0.0) c += textureGrad(t, p.xy, dx.xy, dy.xy) * w.z;
    return c;
  }
  // nachylenia z trzech stron złożone w jedną poprawkę normalnej; a = średnia z kanału b
  vec4 triBump(sampler2D t, vec3 p, vec3 w) {
    vec3 dx = dFdx(p), dy = dFdy(p);
    vec4 r = vec4(0.0);
    if (w.x > 0.0) { vec3 s = textureGrad(t, p.zy, dx.zy, dy.zy).rgb; s.xy = s.xy * 2.0 - 1.0; r += vec4(0.0, s.y, s.x, s.z) * w.x; }
    if (w.y > 0.0) { vec3 s = textureGrad(t, p.xz, dx.xz, dy.xz).rgb; s.xy = s.xy * 2.0 - 1.0; r += vec4(s.x, 0.0, s.y, s.z) * w.y; }
    if (w.z > 0.0) { vec3 s = textureGrad(t, p.xy, dx.xy, dy.xy).rgb; s.xy = s.xy * 2.0 - 1.0; r += vec4(s.x, s.y, 0.0, s.z) * w.z; }
    return r;
  }
`;

/** Wspólny koniec: gotowa normalna świata trafia do shadera three.js. */
const USE_NORMAL = /* glsl */ `normal = normalize((viewMatrix * vec4(gNormal, 0.0)).xyz);`;

/** Ściany (kolor z wierzchołków) i wierzchy (kolor ze zdjęcia z góry, które mówi też, gdzie rośnie mech). */
export function patchRock(material: MeshStandardMaterial, rock: Texture, rockNormal: Texture, top: boolean, light: boolean): void {
  material.normalMap = null; // własne rzutowanie zamiast UV
  if (!top) material.map = null;
  material.customProgramCacheKey = () => `skala:${top}:${light}`;
  material.onBeforeCompile = (shader: WebGLProgramParametersWithUniforms) => {
    Object.assign(shader.uniforms, NOISE, { uRock: { value: rock }, uRockNormal: { value: rockNormal } });
    const head = `${top ? '#define WIERZCH\n' : ''}${light ? '#define LEKKO\n' : ''}`;
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nattribute vec4 _maski;\nvarying vec4 vMasks;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvMasks = _maski;');
    shader.fragmentShader = head + shader.fragmentShader
      .replace('#include <common>', `#include <common>\nvarying vec4 vMasks;\n${TRIPLANAR}`)
      .replace('#include <color_fragment>', /* glsl */ `#include <color_fragment>
        vec3 wn = normalize(vWorldNormal);
        vec3 w = triWeights(wn);
        vec3 q = vWorld / 3.0;
        float near = 1.0 - smoothstep(3.0, 14.0, distance(vWorld, cameraPosition));

        vec3 stone = tri(uRock, q, w).rgb;
        vec4 bump = triBump(uRockNormal, q, w);
        #ifndef LEKKO
          // z bliska drugi, drobniejszy odczyt tej samej skały: faktura nie rozmywa się przy nosie
          if (near > 0.0) {
            vec4 fine = triBump(uRockNormal, q * 4.3 + 0.37, w);
            bump.xyz += fine.xyz * 0.45 * near;
            stone *= 1.0 + (fine.w - 0.5) * 0.35 * near;
          }
        #endif
        gHeight = bump.w;
        float hollow = 1.0 - gHeight;
        float large = tri(uNoise, vWorld / 11.0, w).a;    // plamy co kilka metrów: kafelek przestaje się powtarzać
        float mid = tri(uNoise, vWorld / 2.7 + 0.3, w).a;
        float up = vMasks.r * vMasks.r * 10.0;            // metry nad gruntem
        float groove = vMasks.g;

        #ifdef WIERZCH
          // zieleń na zdjęciu z góry to mech: robimy z niej maskę, a sam kamień odbarwiamy
          vec3 photo = diffuseColor.rgb;
          float green = smoothstep(0.02, 0.13, photo.g - photo.b - 0.75 * max(photo.r - photo.g, 0.0));
          float lum = dot(photo, vec3(0.2126, 0.7152, 0.0722));
          diffuseColor.rgb = mix(photo, vec3(lum) * vec3(1.05, 1.0, 0.91), 0.55 + 0.4 * green) * (0.85 + 0.5 * green);
          diffuseColor.rgb *= mix(vec3(1.0), stone / vec3(0.50, 0.47, 0.40), 0.85);
        #else
          float green = 0.0;
          diffuseColor.rgb *= stone;
        #endif
        diffuseColor.rgb *= (0.62 + 0.42 * large) * vec3(0.97, 1.0, 0.98);

        // --- wilgoć: od ziemi w górę, dłużej w zagłębieniach, z zaciekami i poszarpaną granicą
        float streak = texture2D(uNoise, vec2((vWorld.x + vWorld.z) * 0.33, vWorld.y * 0.045)).a;
        gWet = 1.25 - up / 1.8 + (mid - 0.5) * 1.1 + (streak - 0.5) * 0.9 + hollow * 0.3 + groove * 0.25;
        gWet = smoothstep(0.15, 0.95, gWet);
        #ifndef WIERZCH
          gWet = max(gWet, smoothstep(0.60, 0.78, streak) * 0.55 * smoothstep(0.02, 0.3, vLight.a));   // zacieki
        #endif
        diffuseColor.rgb *= mix(vec3(1.0), vec3(0.36, 0.34, 0.30), gWet);

        // --- glony: cienki zielony nalot na wilgotnym dole, faktura skały zostaje
        float algae = smoothstep(0.35, 0.9, gWet) * smoothstep(0.30, 0.62, large * 0.5 + mid * 0.5)
          * (1.0 - groove * 0.7) * (1.0 - smoothstep(1.2, 2.8, up)) * smoothstep(0.0, 0.12, vLight.a);
        diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.072, 0.092, 0.036) * (0.6 + 0.8 * gHeight), algae * 0.55);

        // --- mech: osobna warstwa na półkach i wierzchach, najpierw wypełnia zagłębienia
        vec4 cushion = triBump(uNoise, vWorld / 0.9, w);
        #ifndef LEKKO
          if (near > 0.0) {
            vec4 leaves = triBump(uNoise, vWorld / 0.21 + 0.6, w);   // drobne listki widoczne tylko z bliska
            cushion.xyz += leaves.xyz * 0.9 * near;
            cushion.w = clamp(cushion.w + (leaves.w - 0.5) * 0.7 * near, 0.0, 1.0);
          }
        #endif
        float ledge = smoothstep(0.25, 0.75, wn.y);
        float m = ledge * (0.52 + (mid - 0.5) * 1.5 + (large - 0.5) * 1.2) * smoothstep(0.03, 0.25, vLight.a);
        m = max(m, green * (0.62 + (mid - 0.5) * 0.8) * smoothstep(-0.1, 0.35, wn.y));
        m = max(m, vMasks.b * smoothstep(-0.25, 0.5, wn.y) * (0.55 + (mid - 0.5) * 1.6));
        m *= vMasks.a;                                    // a = 0: niska półka, po której się chodzi
        gMoss = clamp((cushion.w * 0.45 + m * 1.5 - gHeight * 0.55 - 0.52) / 0.16, 0.0, 1.0);
        vec3 mossColor = mix(vec3(0.020, 0.030, 0.008), vec3(0.120, 0.150, 0.030), cushion.w * cushion.w * 1.2);
        mossColor = mix(mossColor, mossColor * vec3(1.35, 1.05, 0.75), smoothstep(0.45, 0.75, large));
        // włoski na brzegu poduszki łapią światło z boku
        float rim = pow(1.0 - clamp(dot(wn, normalize(cameraPosition - vWorld)), 0.0, 1.0), 3.0);
        mossColor += vec3(0.05, 0.06, 0.018) * rim;
        diffuseColor.rgb = mix(diffuseColor.rgb, mossColor, gMoss);

        gNormal = normalize(wn + mix(bump.xyz * mix(0.95, 0.6, gWet), cushion.xyz * 1.5 * (0.35 + 0.65 * near), gMoss));`)
      .replace('#include <roughnessmap_fragment>', /* glsl */ `
        float roughnessFactor = mix(0.93 - 0.10 * gHeight, 0.30 + 0.25 * gHeight, gWet);
        roughnessFactor = mix(roughnessFactor, 0.96, gMoss);`)
      .replace('#include <normal_fragment_maps>', USE_NORMAL);
  };
}

/**
 * Grunt: mokry przy kałużach i skałach, a w kałużach gładka, brązowa woda.
 * Woda z próchnicą to filtr, nie farba: przepuszcza czerwień, zatrzymuje błękit. Przy brzegu widać więc
 * bursztynowe dno, a na środku, gdzie jest głębiej i dno jest ciemne, woda robi się prawie czarna.
 *
 * floor to maska z blender/floor.py: r = głębokość wody od -15 do +15 cm (0,5 = brzeg), g = błoto,
 * b = odległość od skały / 4 m. Siatka ma w kałuży płaską taflę, a dno i brzeg dorysowuje shader.
 */
const MIRROR_UNIFORMS = 'uniform sampler2D uMirror;\nuniform mat4 uMirrorMatrix;\nuniform float uMirrorY;\nuniform float uMirrorOn;\n';

/** Odbicie skał z reflections.ts zamiast samego nieba. Cienka woda na brzegu odbija nieostro. */
const MIRROR_LOOKUP = /* glsl */ `
  {
    float level = 1.0 - smoothstep(0.012, 0.035, abs(vWorld.y - uMirrorY));
    float share = uMirrorOn * level * max(gWater, gFilm * 0.7);
    if (share > 0.001) {
      vec4 at = uMirrorMatrix * vec4(vWorld, 1.0);
      vec2 ripple = (texture2D(uNoise, vWorld.xz / 3.1).ba - 0.5) * 0.006   // ledwo widoczne drżenie tafli
        + gRing * 0.34;                                                        // krąg po kropli łamie odbicie
      radiance = mix(radiance, textureLod(uMirror, at.xy / at.w + ripple, (1.0 - gWater) * 3.0).rgb, share);
    }
  }
  #include <lights_fragment_end>`;

/** Skany gruntu z scripts/pack-ground.mjs: [barwa, kształt]. */
export const GROUND_SETS = ['piasek', 'bloto', 'sciolka', 'zwir'] as const;
export type GroundMaps = Record<(typeof GROUND_SETS)[number], [Texture, Texture]>;

/**
 * Grunt z czterech skanów: piasek na ścieżkach i w przejściach, błoto przy wodzie, ściółka w lesie, żwir pod
 * okapami i w rynienkach. Do tego goła skała (ta sama co na ścianach), mech oraz koleiny i ślady butów.
 * Na granicy wygrywa ten, który w danym punkcie jest wyższy, więc ziarna piasku wystają z błota,
 * zamiast się z nim rozmywać. Ta sama wysokość decyduje, które zagłębienia zalewa woda.
 */
const GROUND_HEAD = /* glsl */ `
  uniform sampler2D uNoise, uFloor, uSandColor, uSandShape, uMudColor, uMudShape, uLitterColor, uLitterShape,
    uGravelColor, uGravelShape, uRock, uRockNormal;
  float gWet, gFilm, gWater, gRough, gCavity;
  vec2 gSlope;
  vec3 gArea;                 // ile tu piasku, błota i ściółki
  vec3 gExtra;                // żwir, goła skała, mech
  vec4 gPrint;                // najbliższy ślad buta: środek, kąt, 1 = lewy, 2 = prawy, 0 = brak
  float gSoft;                // jak głęboko odciska się but
  float gTurn;                // który z dwóch ułożeń skanu: 0 = prosto, 1 = obrócony
  float gLevel;               // poziom szczegółów głębi dla skanu o boku 1 m
  float gNoiseLevel;          // to samo dla kafelka szumu o boku 2,3 m
  uniform float uGroundDepth; // 0 podczas rysowania lustra: w odbiciu głębi gruntu i tak nie widać
  vec2 gDx, gDy;              // zmiana położenia między pikselami, dla wyboru poziomu szczegółów
  const vec3 TILE = vec3(2.0, 2.3, 2.0);                 // rozmiar skanów w metrach
  const float GRAVEL_TILE = 1.6, ROCK_TILE = 3.0;
  const float RELIEF = 0.070;                            // metry między najniższym a najwyższym punktem skanu
  const mat2 TURN = mat2(0.788, 0.616, -0.616, 0.788);   // drugie ułożenie, żeby nie było widać powtarzania

  vec2 place(vec2 p, float size, bool turned) { return turned ? TURN * (p / size) * 0.87 + 0.37 : p / size; }
  vec4 look(sampler2D t, vec2 p, float size, bool turned) {
    vec2 dx = gDx / size, dy = gDy / size;
    if (turned) { dx = TURN * dx * 0.87; dy = TURN * dy * 0.87; }
    return textureGrad(t, place(p, size, turned), dx, dy);
  }
  /** Barwa i wysokość (a). slope = nachylenie. */
  vec4 scan(sampler2D color, sampler2D shape, vec2 p, float size, out vec2 slope) {
    vec4 c = vec4(0.0);
    slope = vec2(0.0);
    for (int i = 0; i < 2; i++) {
      bool turned = i == 1;
      float w = turned ? gTurn : 1.0 - gTurn;
      if (w < 0.01) continue;
      vec3 s = look(shape, p, size, turned).rgb;
      vec2 tilt = s.rg * 2.0 - 1.0;
      c += w * vec4(look(color, p, size, turned).rgb, s.b);
      slope += w * (turned ? tilt * TURN : tilt);
    }
    return c;
  }
  /** Grudy i dołki po kilkanaście centymetrów, których nie ma ani w siatce, ani w skanach. */
  float lumps(vec2 p) { return (textureGrad(uNoise, TURN * p / 2.3, TURN * gDx / 2.3, TURN * gDy / 2.3).a - 0.5) * 0.40; }
  /**
   * Wysokość dla głębi: bez szczegółów poniżej ok. 3 cm. Pojedyncze źdźbło byłoby pionową ścianką,
   * po której skan rozciąga się w smugi i "zęby grzebienia"; drobne ziarno robi nachylenie i barwa.
   */
  /**
   * Maska z blender/floor.py ma trzy części jedna pod drugą: 0 = woda i błoto, 1 = formy, 2 = ślady butów.
   * p to położenie w świecie. Trzecią część czyta się tylko przez texelFetch, bo zawiera liczby, a nie obraz.
   */
  vec4 mask(vec2 p, float part) {
    vec2 uv = clamp(p / vec2(120.0, 90.0) + 0.5, 0.0006, 0.9994);
    return textureLod(uFloor, vec2(uv.x, (uv.y + part) / 3.0), 0.0);
  }
  vec4 findPrint(vec2 p) {
    ivec2 cell = ivec2(floor((p + vec2(60.0, 45.0)) * 10.0));
    if (cell.x < 0 || cell.y < 0 || cell.x > 1199 || cell.y > 899) return vec4(0.0);
    vec3 v = floor(texelFetch(uFloor, cell + ivec2(0, 1800), 0).rgb * 255.0 + 0.5);
    if (v.b < 64.0) return vec4(0.0);
    vec2 middle = (vec2(cell * 10 + 5) + v.rg - 128.0) / 100.0 - vec2(60.0, 45.0);
    return vec4(middle, mod(v.b, 64.0) / 64.0 * 6.2831853, floor(v.b / 64.0));
  }
  /** Odcisk podeszwy w metrach: wgłębienie z bieżnikiem i wyciśnięty brzeg. */
  float footprint(vec2 p) {
    if (gPrint.w < 0.5) return 0.0;
    vec2 d = p - gPrint.xy;
    float c = cos(gPrint.z), s = sin(gPrint.z);
    d = vec2(d.x * c + d.y * s, d.y * c - d.x * s);             // x do palców, y w bok
    if (gPrint.w > 1.5) d.y = -d.y;                             // prawy but to lustro lewego
    float front = length((d - vec2(0.055, -0.004)) / vec2(0.092, 0.049)) - 1.0;
    float heel = length((d - vec2(-0.092, 0.006)) / vec2(0.052, 0.034)) - 1.0;
    float arch = length((d - vec2(-0.02, 0.008)) / vec2(0.075, 0.028)) - 1.0;
    float edge = min(min(front, heel), arch) * 0.045;           // metry od brzegu podeszwy, ujemne w środku
    float inside = smoothstep(0.004, -0.007, edge);
    float tread = smoothstep(0.35, 0.65, abs(fract(d.x / 0.026 + 0.35 * abs(d.y) / 0.026) - 0.5) * 2.0);
    return gSoft * (-inside * (0.024 - 0.004 * tread + 0.05 * max(d.x, 0.0)) + 0.008 * exp(-pow((edge - 0.014) / 0.011, 2.0)));
  }
  vec2 gRagged;               // poszarpany brzeg: maska ma oczka co 10 cm, więc przesuwamy odczyt drobnym szumem
  /** Wszystko, co jest większe od ziarna: grudy, koleiny, rynienki i ślady. Jednostka: RELIEF. */
  float ruts(vec2 p) { return (mask(p + gRagged, 1.0).r - 0.5) * 0.16 / RELIEF + footprint(p) / RELIEF; }
  float forms(vec2 p) { return lumps(p) + ruts(p); }
  float scanHeight(sampler2D shape, vec2 p, float size) {
    float level = gLevel - log2(size);
    if (gTurn < 0.01 || gTurn > 0.99) return textureLod(shape, place(p, size, gTurn > 0.5), level).b;
    return mix(textureLod(shape, place(p, size, false), level).b, textureLod(shape, place(p, size, true), level).b, gTurn);
  }
  /** Wysokość gruntu w punkcie p, od ok. 0 do 1. */
  float relief(vec2 p) {
    // tańszy odczyt szumu niż w lumps(): ta funkcja liczy się kilkanaście razy na piksel
    float h = (textureLod(uNoise, TURN * p / 2.3, gNoiseLevel).a - 0.5) * 0.40 + ruts(p);
    if (gArea.x > 0.03) h += gArea.x * scanHeight(uSandShape, p, TILE.x);
    if (gArea.y > 0.03) h += gArea.y * scanHeight(uMudShape, p, TILE.y);
    if (gArea.z > 0.03) h += gArea.z * scanHeight(uLitterShape, p, TILE.z);
    if (gExtra.x > 0.03) h += gExtra.x * (scanHeight(uGravelShape, p, GRAVEL_TILE) + 0.05);
    if (gExtra.y > 0.03) h += gExtra.y * (textureLod(uRockNormal, p / ROCK_TILE, gLevel - 0.6).b * 0.7 + 0.35);
    return h + gExtra.z * 0.25;
  }
  /**
   * Głębia (parallax occlusion): idziemy wzdłuż promienia wzroku w dół, aż trafi w grudkę. Dzięki temu
   * bliższe ziarna zasłaniają dalsze. Zwraca punkt na mapie, który naprawdę widać.
   */
  vec2 dig(vec2 p, vec3 toEye, float amount) {
    vec2 slide = -toEye.xz / max(toEye.y, 0.28) * RELIEF * 0.7 * amount;   // na całą głębokość; pełne RELIEF żłobi smugi na stromych grudach
    // krok to najwyżej ok. 1,5 cm w poziomie, a wysokość nie ma szczegółów poniżej 3 cm, więc nic nie przeskoczymy.
    // Dalej, gdzie głębia zanika, wystarczy mniej kroków. To najdroższa pętla w całej scenie.
    float steps = ceil(mix(14.0, 7.0, toEye.y) * (0.4 + 0.6 * amount));
    float level = 1.0, step_ = 1.0 / steps;
    vec2 q = p - slide * 0.5;                                        // siatka leży w połowie wysokości
    float above = level - relief(q), before = above;
    for (float i = 0.0; i < steps && above > 0.0; i++) {
      before = above;
      level -= step_;
      q += slide * step_;
      above = level - relief(q);
    }
    // trafienie leży między dwoma ostatnimi krokami: przecięcie prostych, raz poprawione
    float back = clamp(above / min(above - before, -1e-4), 0.0, 1.0);
    if (above > 0.0 || before == above) return q;
    vec2 hit = q - slide * step_ * back;
    float error = level + step_ * back - relief(hit);
    if (error > 0.0) back *= 1.0 - error / max(error - above, 1e-4);
    else back += (1.0 - back) * error / min(error - before, -1e-4);
    return q - slide * step_ * back;
  }`;

export function patchGround(material: MeshStandardMaterial, floor: Texture, maps: GroundMaps, rock: Texture, rockNormal: Texture, lowPower: boolean): void {
  const mirror = !lowPower;
  material.map = material.normalMap = null; // zastępują je skany
  material.customProgramCacheKey = () => `grunt|${lowPower}`;
  const scans = {
    uSandColor: { value: maps.piasek[0] }, uSandShape: { value: maps.piasek[1] },
    uMudColor: { value: maps.bloto[0] }, uMudShape: { value: maps.bloto[1] },
    uLitterColor: { value: maps.sciolka[0] }, uLitterShape: { value: maps.sciolka[1] },
    uGravelColor: { value: maps.zwir[0] }, uGravelShape: { value: maps.zwir[1] },
    uRock: { value: rock }, uRockNormal: { value: rockNormal },
  };
  material.onBeforeCompile = (shader: WebGLProgramParametersWithUniforms) => {
    Object.assign(shader.uniforms, GROUND_NOISE, scans, { uFloor: { value: floor } }, GROUND_DEPTH, RINGS, mirror ? MIRROR : {});
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>\n${lowPower ? '#define LEKKO\n' : MIRROR_UNIFORMS}${GROUND_HEAD}${RING_HEAD}`)
      .replace('#include <color_fragment>', /* glsl */ `#include <color_fragment>
        gDx = dFdx(vWorld.xz);
        gDy = dFdy(vWorld.xz);
        float blot = texture2D(uNoise, mat2(0.92, 0.39, -0.39, 0.92) * vWorld.xz / 2.9).a;
        float blot2 = texture2D(uNoise, mat2(0.53, -0.85, 0.85, 0.53) * vWorld.xz / 9.3 + 0.4).a;
        float grit = texture2D(uNoise, vWorld.xz / 0.55 + 0.2).a;
        float near = 1.0 - smoothstep(0.004, 0.02, length(fwidth(vWorld.xz)));   // z daleka drobny szum tylko migocze
        vec4 dno = mask(vWorld.xz, 0.0);
        // ile czego: barwa z Blendera zna ścieżki (jasne) i las (zielonkawy), maska dna zna przejścia i błoto
        float mudShare = dno.g * smoothstep(0.38, 0.68, blot * 0.5 + grit * 0.5 + 0.25 * dno.g);
        float passage = 1.0 - smoothstep(0.35, 0.75, dno.b + (blot2 - 0.5) * 0.3);
        float sandShare = max(smoothstep(0.45, 0.75, vColor.r), passage * smoothstep(0.35, 0.6, blot2 * 0.6 + blot * 0.4));
        gArea = vec3(sandShare * (1.0 - mudShare), mudShare, (1.0 - sandShare) * (1.0 - mudShare));
        gRagged = (texture2D(uNoise, vWorld.xz / 0.9).ba - 0.5) * 0.11;
        vec3 form = mask(vWorld.xz + gRagged, 1.0).rgb;
        // progi z szumem: kępy mają wyraźny, poszarpany brzeg zamiast mgiełki
        float gravelHere = smoothstep(0.40, 0.66, form.g + (grit - 0.5) * 0.5);
        // goła skała kończy się przy wodzie, bo wystawałaby z kałuży i psuła odbicie
        float rockHere = smoothstep(0.66, 0.82, form.b + (blot - 0.5) * 0.25) * smoothstep(0.49, 0.40, dno.r + (grit - 0.5) * 0.06);
        float mossHere = smoothstep(0.38, 0.16, form.b + (grit - 0.5) * 0.25);
        gExtra = vec3(gravelHere * (1.0 - rockHere), rockHere, mossHere);
        gArea *= (1.0 - gravelHere) * (1.0 - rockHere);
        gPrint = findPrint(vWorld.xz);
        gSoft = (0.65 + 0.45 * max(mudShare, dno.g)) * (1.0 - 0.75 * gravelHere) * (1.0 - rockHere) * (1.0 - 0.6 * mossHere);
        gLevel = max(log2(max(length(gDx), length(gDy)) * 1024.0), 5.0);
        vec3 toEye = cameraPosition - vWorld;
        float away = length(toEye);
        toEye /= away;
        vec2 spot = vWorld.xz;
        #ifdef LEKKO
          gTurn = 0.0;
        #else
          gTurn = smoothstep(0.47, 0.53, blot2);
          float deep = 1.0 - smoothstep(5.0, 11.0, away);
          // pod głębszą wodą dno jest prawie czarne i gładkie
          deep *= uGroundDepth * (1.0 - smoothstep(0.68, 0.76, dno.r));
          gNoiseLevel = max(log2(max(length(gDx), length(gDy)) * 256.0 / 2.3), 0.0);
          if (deep > 0.0) spot = dig(spot, toEye, deep);
        #endif
        // czytamy tylko te skany, które w tym miejscu w ogóle leżą (ściółka służy też za kształt mchu)
        vec2 sandSlope = vec2(0.0), mudSlope = vec2(0.0), litterSlope = vec2(0.0);
        vec4 sand = vec4(0.0), wetMud = vec4(0.0), litter = vec4(0.0);
        if (gArea.x > 0.004) sand = scan(uSandColor, uSandShape, spot, TILE.x, sandSlope);
        if (gArea.y > 0.004) wetMud = scan(uMudColor, uMudShape, spot, TILE.y, mudSlope);
        if (gArea.z > 0.004 || gExtra.z > 0.0) litter = scan(uLitterColor, uLitterShape, spot, TILE.z, litterSlope);
        vec4 gravel = vec4(0.0), stone = vec4(0.0);
        vec2 gravelSlope = vec2(0.0), stoneSlope = vec2(0.0);
        if (gExtra.x > 0.004) gravel = scan(uGravelColor, uGravelShape, spot, GRAVEL_TILE, gravelSlope);
        if (gExtra.y > 0.004) {
          vec2 dx = gDx / ROCK_TILE, dy = gDy / ROCK_TILE;
          vec3 shape = textureGrad(uRockNormal, spot / ROCK_TILE, dx, dy).rgb;
          stone = vec4(textureGrad(uRock, spot / ROCK_TILE, dx, dy).rgb, shape.b);
          stoneSlope = (shape.rg * 2.0 - 1.0) * 1.1;
        }
        vec3 heights = vec3(sand.a, wetMud.a, litter.a);
        vec2 heights2 = vec2(gravel.a + 0.05, stone.a * 0.7 + 0.2);
        vec3 share = gArea * 1.6 + heights * step(0.004, gArea);
        vec2 share2 = gExtra.xy * 1.6 + heights2 * step(0.004, gExtra.xy);
        float best = max(max(share.x, max(share.y, share.z)), max(share2.x, share2.y));
        share = max(share - best + 0.2, 0.0) * step(0.004, gArea);
        share2 = max(share2 - best + 0.2, 0.0) * step(0.004, gExtra.xy);
        float total = share.x + share.y + share.z + share2.x + share2.y;
        share /= total;
        share2 /= total;
        float mud = share.y;
        float shape = forms(spot);
        float height = dot(share, heights) + dot(share2, heights2) - 0.5 + shape;
        gSlope = share.x * sandSlope + share.y * mudSlope + share.z * litterSlope + share2.x * gravelSlope + share2.y * stoneSlope;
        // but wgniata ziarno na płasko, więc w odcisku skan słabnie, a widać podeszwę
        float sole = gPrint.w < 0.5 ? 0.0 : smoothstep(0.003, 0.011, -footprint(spot) / max(gSoft, 0.05)) * smoothstep(0.15, 0.5, gSoft);
        gSlope *= 1.0 - 0.75 * sole;
        // nachylenie grud, kolein i śladów liczymy z różnicy wysokości na 1 cm
        gSlope -= vec2(forms(spot + vec2(0.01, 0.0)) - shape, forms(spot + vec2(0.0, 0.01)) - shape) * RELIEF / 0.01;
        // ciemne szczeliny są już w barwie skanów (pack-ground.mjs); tu tylko gasimy w nich połysk
        gCavity = 1.0 - clamp(0.1 - height * 1.5, 0.0, 0.7);
        float grain = 1.0;
        #ifndef LEKKO
          // z bliska dochodzi druga, kilka razy gęstsza warstwa ziarna
          float close = 1.0 - smoothstep(1.8, 4.5, away);
          if (close > 0.0) {
            vec3 fine = textureGrad(uSandShape, spot * 2.7 + 0.13, gDx * 2.7, gDy * 2.7).rgb;
            gSlope += (fine.rg * 2.0 - 1.0) * 0.8 * close;
            grain = 1.0 - clamp((0.5 - fine.b) * 1.6, -0.25, 0.40) * close;
          }
        #endif
        // skany są zrobione w miękkim świetle: wyostrzamy różnice jasności między ziarnami
        sand.rgb *= pow(dot(sand.rgb, vec3(0.333)) / 0.205 + 0.02, 0.45);
        wetMud.rgb *= pow(dot(wetMud.rgb, vec3(0.333)) / 0.205 + 0.02, 0.35);
        litter.rgb *= pow(dot(litter.rgb, vec3(0.333)) / 0.205 + 0.02, 0.6);
        // przy skałach barwa z Blendera jest bardzo ciemna (tam miało być samo błoto), więc piasek ją rozjaśnia
        diffuseColor.rgb = share.x * sand.rgb * max(vColor.rgb, vec3(0.50, 0.41, 0.30)) + share.y * wetMud.rgb * max(vColor.rgb * 0.5, vec3(0.20, 0.165, 0.125))
          + share.z * litter.rgb * max(vColor.rgb, vec3(0.21, 0.17, 0.115));
        diffuseColor.rgb += share2.x * gravel.rgb * max(vColor.rgb, vec3(0.50, 0.44, 0.35)) + share2.y * stone.rgb * vec3(0.36, 0.335, 0.28) * (0.75 + 0.5 * blot);
        // dno śladów i kolein dostaje mniej światła i dłużej trzyma wilgoć
        vec3 packed = share.x * max(vColor.rgb, vec3(0.50, 0.41, 0.30)) + share.y * max(vColor.rgb * 0.5, vec3(0.20, 0.165, 0.125))
          + share.z * max(vColor.rgb, vec3(0.21, 0.17, 0.115)) + share2.x * vec3(0.50, 0.44, 0.35) + share2.y * vec3(0.36, 0.335, 0.28);
        diffuseColor.rgb = mix(diffuseColor.rgb, packed * 0.17, 0.55 * sole);
        float pressed = max(smoothstep(0.1, 0.8, -shape), 0.8 * sole);
        diffuseColor.rgb *= 1.0 - 0.48 * pressed;
        // mech: najpierw w zagłębieniach, na końcu przykrywa wszystko
        vec3 cushion = textureGrad(uNoise, spot / 0.55, gDx / 0.55, gDy / 0.55).rgb;
        vec3 tips = textureGrad(uNoise, TURN * spot / 0.13, TURN * gDx / 0.13, TURN * gDy / 0.13).rgb;
        // brzeg się strzępi: najpierw pojedyncze gałązki mchu, dopiero dalej zwarta poduszka
        float mossy = gExtra.z <= 0.0 ? 0.0 : smoothstep(0.36, 0.74, gExtra.z * 0.66 + (cushion.b - 0.5) * 0.45 + (tips.b - 0.5) * 0.30 + (0.5 - litter.a) * 0.30);
        // ciemno między poduszkami, jasne i żółtawe końce gałązek na wierzchu
        vec3 mossColor = mix(vec3(0.014, 0.020, 0.006), vec3(0.060, 0.078, 0.018), smoothstep(0.15, 0.85, cushion.b * 0.55 + tips.b * 0.45));
        mossColor += vec3(0.085, 0.095, 0.022) * smoothstep(0.50, 0.95, tips.b) * (0.35 + 0.65 * cushion.b);
        diffuseColor.rgb = mix(diffuseColor.rgb, mossColor * (0.75 + 0.5 * blot2) * mix(0.55, 1.35, smoothstep(0.25, 0.75, cushion.b)), mossy);
        gSlope = mix(gSlope, (cushion.rg * 2.0 - 1.0) * 1.1 + (tips.rg * 2.0 - 1.0) * TURN * 0.8 + litterSlope * 0.25, mossy);
        // metry nad (-) albo pod (+) wodą: grudki wystają z wody, a dołki obok niej są zalane
        float rim = (dno.r - 0.5) * 0.30 + (blot - 0.5) * 0.010 - height * RELIEF * 0.45 * near;
        gWater = smoothstep(-0.0005, 0.0020, rim);
        gFilm = smoothstep(-0.006, -0.0005, rim);                          // cienka woda tylko przy samym brzegu
        gWet = max(smoothstep(-0.055, -0.012, rim), mud * 0.85);
        // mokre jest ciemne, ale matowe. Lśnią tylko dołki, w których stoi woda, i to nie wszędzie
        float soaked = smoothstep(0.45, 0.7, blot * 0.6 + grit * 0.4) * smoothstep(0.02, -0.16, height) * gWet;
        gRough = dot(share, vec3(mix(0.97, 0.86, gWet), 0.82, mix(0.95, 0.84, gWet))) + share2.x * mix(0.92, 0.66, gWet) + share2.y * mix(0.90, 0.48, gWet);
        gRough = mix(gRough, 0.30, soaked * mix(0.5, 1.0, mud));
        gRough = mix(gRough, 0.45, pressed * mud * smoothstep(0.35, 0.6, blot));       // w śladach i koleinach stoi wilgoć
        gRough = mix(gRough, 0.96, mossy);
        diffuseColor.rgb *= 0.82 + 0.36 * blot2;
        diffuseColor.rgb *= mix(vec3(1.0), vec3(0.55, 0.52, 0.47), gWet * (1.0 - 0.4 * mud) * (1.0 - 0.5 * mossy));
        diffuseColor.rgb *= mix(grain, 1.0, gWater * 0.7);
        if (gWater > 0.0) {
          float depth = max(rim, 0.0);
          gRing = rings(vWorld.xz, max(length(gDx), length(gDy))) * gWater;
          vec3 bed = mix(diffuseColor.rgb, vec3(0.023, 0.0185, 0.0135) * (0.6 + 0.8 * blot), smoothstep(0.0, 0.05, depth));
          float slant = sqrt(1.0 - (1.0 - toEye.y * toEye.y) / 1.777);     // cosinus kąta pod wodą, po załamaniu
          vec3 passed = exp(-vec3(3.5, 7.5, 22.0) * depth * (1.0 + 1.0 / slant));   // pochłanianie na metr
          vec3 silt = vec3(0.0100, 0.0084, 0.0062);                         // trochę zawiesiny w wodzie
          // fala skupia i rozprasza światło na dnie, więc krąg widać też tam, gdzie nic się nie odbija
          float lens = clamp(1.0 + 2.2 * (gRing.x + gRing.y), 0.3, 2.2);
          diffuseColor.rgb = mix(diffuseColor.rgb, (bed * passed + silt * (1.0 - passed)) * lens, gWater);
        }`)
      .replace('#include <roughnessmap_fragment>', 'float roughnessFactor = mix(mix(gRough, 0.25, gFilm), 0.05, gWater);')
      // three.js zakłada 4% odbicia na wprost, woda ma 2%: patrząc z góry, widać dno zamiast nieba
      .replace('#include <lights_physical_fragment>', /* glsl */ `#include <lights_physical_fragment>
        material.specularColor = material.specularColorBlended = vec3(mix(0.04 * gCavity, 0.02, max(gFilm, gWater)));   // w szczelinie nic się nie odbija`)
      .replace('#include <lights_fragment_end>', mirror ? MIRROR_LOOKUP : '#include <lights_fragment_end>')
      .replace('#include <normal_fragment_maps>', /* glsl */ `#include <normal_fragment_maps>
        // skany leżą płasko na mapie, więc nachylenie x i y kafelka to po prostu x i z świata
        vec3 bumpy = normalize(vWorldNormal) + vec3(gSlope.x, 0.0, gSlope.y) * 1.25;
        bumpy = mix(normalize(bumpy), vec3(0.0, 1.0, 0.0), max(gWater, gFilm * 0.8));   // cienka woda wygładza ziarno gruntu
        bumpy.xz -= gRing;
        normal = normalize((viewMatrix * vec4(normalize(bumpy), 0.0)).xyz);`);
  };
}
