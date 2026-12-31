/**
 * Powierzchnia skał i gruntu: piaskowiec, wilgoć, glony, mech i kałuże.
 *
 * Tekstura jest rzutowana z trzech stron świata (triplanar) i mieszana według kierunku ściany, więc nie
 * rozciąga się pod okapami. Na telefonie wystarczają dwie najważniejsze strony (LEKKO).
 * Jedna maska wilgoci steruje naraz barwą, szorstkością i wypukłościami, tak jak w naturze.
 */
import {
  DataTexture, LinearFilter, LinearMipmapLinearFilter, Mesh, MeshStandardMaterial, RedFormat, RepeatWrapping, RGBAFormat,
  Vector3, type Texture, type WebGLProgramParametersWithUniforms,
} from 'three';

/** Kafelek szumu liczony przy starcie (nic nie waży w pobieraniu). rg = nachylenie mchu, b = wysokość mchu, a = plamy. */
function makeNoise(): DataTexture {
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
  const sum = (cells: number[], gain: number): Float32Array => {
    const layers = cells.map(layer);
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

/** Mapa kałuż: jak daleko do brzegu wody (jasne = woda). Kształty bierzemy z obiektu "kaluze" z Blendera. */
function puddleMap(puddles: Mesh): DataTexture {
  const W = 1200, H = 900; // piksel = 10 cm
  const pixels = new Uint8Array(W * H);
  const position = puddles.geometry.getAttribute('position');
  const groups: Vector3[][] = [];
  for (let i = 0; i < position.count; i++) {
    const p = new Vector3().fromBufferAttribute(position, i).applyMatrix4(puddles.matrixWorld);
    // kałuże leżą co najmniej 7 m od siebie, więc bliskie punkty należą do tej samej
    const group = groups.find((g) => g[0].distanceTo(p) < 3);
    if (group) group.push(p);
    else groups.push([p]);
  }
  for (const group of groups) {
    const c = group.reduce((sum, p) => sum.add(p), new Vector3()).divideScalar(group.length);
    const rim = group.map((p) => ({ a: Math.atan2(p.z - c.z, p.x - c.x), r: Math.hypot(p.x - c.x, p.z - c.z) })).sort((a, b) => a.a - b.a);
    const radius = (angle: number): number => {
      const next = rim.findIndex((v) => v.a > angle);
      const b = rim[next < 0 ? 0 : next], a = rim[(next < 0 ? rim.length : next === 0 ? rim.length : next) - 1];
      const span = (b.a - a.a + Math.PI * 2) % (Math.PI * 2) || 1;
      return a.r + (b.r - a.r) * (((angle - a.a + Math.PI * 2) % (Math.PI * 2)) / span);
    };
    const px = (c.x + 60) * 10, pz = (c.z + 45) * 10;
    for (let y = Math.floor(pz - 26); y <= pz + 26; y++) for (let x = Math.floor(px - 26); x <= px + 26; x++) {
      if (x < 0 || y < 0 || x >= W || y >= H) continue;
      const dx = (x + 0.5 - px) / 10, dz = (y + 0.5 - pz) / 10;
      const inside = radius(Math.atan2(dz, dx)) - Math.hypot(dx, dz); // metry od brzegu, dodatnie w wodzie
      pixels[y * W + x] = Math.max(0, Math.min(255, Math.round((0.6 + inside / 2.5) * 255)));
    }
  }
  const texture = new DataTexture(pixels, W, H, RedFormat);
  texture.magFilter = texture.minFilter = LinearFilter;
  texture.needsUpdate = true;
  return texture;
}

/**
 * Grunt: mokry przy kałużach i skałach, a w kałużach gładka, brązowa woda.
 * Woda z próchnicą to filtr, nie farba: przepuszcza czerwień, zatrzymuje błękit. Przy brzegu widać więc
 * bursztynowe dno, a na środku, gdzie jest głębiej i dno jest ciemne, woda robi się prawie czarna.
 */
export function patchGround(material: MeshStandardMaterial, puddles: Mesh): void {
  const map = puddleMap(puddles);
  puddles.visible = false; // same kształty; wodę rysuje shader gruntu, więc brzeg jest miękki
  material.customProgramCacheKey = () => 'grunt';
  material.onBeforeCompile = (shader: WebGLProgramParametersWithUniforms) => {
    Object.assign(shader.uniforms, NOISE, { uPuddles: { value: map } });
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nuniform sampler2D uNoise;\nuniform sampler2D uPuddles;\nfloat gWet, gFilm, gWater;')
      .replace('#include <color_fragment>', /* glsl */ `#include <color_fragment>
        float blot = texture2D(uNoise, vWorld.xz / 2.3).a;
        float blot2 = texture2D(uNoise, vWorld.xz / 7.9 + 0.4).a;
        float shore = (texture2D(uPuddles, vWorld.xz / vec2(120.0, 90.0) + 0.5).r - 0.6) * 2.5;
        shore += (blot - 0.5) * 0.55 + (diffuseColor.g - 0.2) * 0.15;      // poszarpany brzeg
        gWater = smoothstep(-0.02, 0.05, shore);
        float mud = 1.0 - smoothstep(0.05, 0.22, vColor.g);                // ciemny kolor z Blendera = błoto przy skałach
        gWet = max(smoothstep(-0.55, -0.05, shore), mud * smoothstep(0.35, 0.65, blot * 0.6 + blot2 * 0.4) * 0.8);
        gFilm = smoothstep(-0.16, -0.02, shore);                           // tuż nad wodą błyszczy cienka warstwa wody
        diffuseColor.rgb *= 0.82 + 0.36 * blot2;
        diffuseColor.rgb *= mix(vec3(1.0), vec3(0.55, 0.52, 0.47), gWet);
        if (gWater > 0.0) {
          float depth = max(shore, 0.0) * 0.14;                            // metry; brzeg opada 1:7
          vec3 bed = mix(diffuseColor.rgb, vec3(0.014, 0.0105, 0.0075) * (0.6 + 0.8 * blot), smoothstep(0.0, 0.05, depth));
          vec3 toEye = normalize(cameraPosition - vWorld);
          float slant = sqrt(1.0 - (1.0 - toEye.y * toEye.y) / 1.777);     // cosinus kąta pod wodą, po załamaniu
          vec3 passed = exp(-vec3(3.5, 7.5, 22.0) * depth * (1.0 + 1.0 / slant));   // pochłanianie na metr
          vec3 silt = vec3(0.0060, 0.0048, 0.0032);                         // trochę zawiesiny w wodzie
          diffuseColor.rgb = mix(diffuseColor.rgb, bed * passed + silt * (1.0 - passed), gWater);
        }`)
      .replace('#include <roughnessmap_fragment>', 'float roughnessFactor = mix(mix(mix(0.96, 0.5, gWet), 0.25, gFilm), 0.05, gWater);')
      // three.js zakłada 4% odbicia na wprost, woda ma 2%: patrząc z góry, widać dno zamiast nieba
      .replace('#include <lights_physical_fragment>', /* glsl */ `#include <lights_physical_fragment>
        material.specularColor = material.specularColorBlended = vec3(mix(0.04, 0.02, max(gFilm, gWater)));`)
      .replace('#include <normal_fragment_maps>', /* glsl */ `#include <normal_fragment_maps>
        normal = normalize(mix(normal, (viewMatrix * vec4(0.0, 1.0, 0.0, 0.0)).xyz, gWater));`);
  };
}
