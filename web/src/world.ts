/** Świat: model z Blendera, niebo, światło i mgła. */
import {
  AgXToneMapping, BackSide, Color, DirectionalLight, DoubleSide, FogExp2, HemisphereLight, InstancedMesh, Mesh, MeshStandardMaterial,
  NeutralToneMapping, PMREMGenerator, Scene, ShaderMaterial, SphereGeometry, Texture, Vector2, Vector3,
  type WebGLRenderer,
} from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { CollisionWorld } from './collision.ts';
import { GROUND, MOODS, SUN_DIRECTION, isBaked, patchLight, setBakedMood, skyColors, useGroundLight, type MoodId } from './light.ts';

/** Kolory dawnego nieba, tylko do porównania. */
const HORIZON = new Color('#c9d6da');
const ZENITH = new Color('#5b8dbd');
/** Osie mapy cieni: w prawo i w górę, patrząc od strony słońca. */
const SUN_RIGHT = new Vector3(0, 1, 0).cross(SUN_DIRECTION).normalize();
const SUN_UP = SUN_DIRECTION.clone().cross(SUN_RIGHT);
/** Drobiazgi, które nie rzucają cienia (oszczędność). */
const NO_SHADOW = /^(paproc|trawa|kamien|grunt|kaluze)/;

export async function loadWorld(scene: Scene, onProgress: (ratio: number) => void): Promise<CollisionWorld> {
  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  const url = `${import.meta.env.BASE_URL}model/diorama.glb`;
  const gltf = await loader.loadAsync(url, (e) => e.total && onProgress(e.loaded / e.total));

  let collision: CollisionWorld | undefined;
  let ground: Mesh | undefined;
  const materials = new Map<string, MeshStandardMaterial>();
  const meshes: Mesh[] = [];
  gltf.scene.updateMatrixWorld(true);
  gltf.scene.traverse((object) => {
    if (!(object instanceof Mesh)) return;
    if (object.name === 'collision') {
      collision = CollisionWorld.fromMesh(object);
      object.visible = false;
      return;
    }
    meshes.push(object);
    const material = object.material as MeshStandardMaterial;
    if (material.name === 'grunt') ground = object;
    object.castShadow = !NO_SHADOW.test(object.name) && !NO_SHADOW.test(object.parent?.name ?? '');
    object.receiveShadow = true;
    if (object instanceof InstancedMesh) object.computeBoundingSphere();
    if (materials.has(material.name)) return;
    for (const map of [material.map, material.normalMap]) if (map) map.anisotropy = 8;
    if (material.alphaTest > 0) makeFoliage(material);
    if (material.name.startsWith('piaskowiec')) material.normalScale.setScalar(0.6);
    materials.set(material.name, material);
  });
  if (!collision) throw new Error('W modelu brakuje obiektu "collision"');
  const tops = materials.get('piaskowiec_wierzchy');
  const sandstone = materials.get('piaskowiec_sciany')?.map;
  if (tops && sandstone) addDetail(tops, sandstone);
  // ten sam materiał (np. drewno) bywa na siatkach z wypalonym światłem i bez niego: wtedy dwie wersje
  const lit = new Map<string, MeshStandardMaterial>();
  for (const mesh of meshes) {
    const source = mesh.material as MeshStandardMaterial;
    const baked = isBaked(mesh);
    const key = `${source.uuid}|${baked}`;
    let material = lit.get(key);
    if (!material) {
      material = source.clone();
      material.onBeforeCompile = source.onBeforeCompile;
      patchLight(material, baked);
      // skała rzuca cień także przednią stroną, inaczej przy jej stopie zostaje jasna kreska
      if (material.name.startsWith('piaskowiec')) material.shadowSide = DoubleSide;
      lit.set(key, material);
    }
    mesh.material = material;
  }
  useGroundLight(ground);
  scene.add(gltf.scene);
  return collision;
}

/**
 * Liście to płaskie kartki z teksturą. three.js odwraca normalną na ich tylnej stronie, przez co
 * połowa korony byłaby czarna. Wyłączamy to: obie strony świecą się tak, jak ustalił Blender.
 */
function makeFoliage(material: MeshStandardMaterial): void {
  material.alphaToCoverage = true; // wygładza brzegi wycięte przez alpha test
  material.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace(
      '#include <normal_fragment_begin>',
      '#include <normal_fragment_begin>\nnormal = normalize( vNormal );',
    );
  };
}

/**
 * Piksel zdjęcia ma na skale ok. 13 cm, więc z bliska wierzchy byłyby rozmyte. Mnożymy je przez
 * drobną teksturę piaskowca ze ścian (podzieloną przez jej średnią, żeby nie zmienić jasności).
 */
function addDetail(material: MeshStandardMaterial, detail: Texture): void {
  material.onBeforeCompile = (shader) => {
    shader.uniforms.detailMap = { value: detail };
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nuniform sampler2D detailMap;')
      .replace(
        '#include <map_fragment>',
        '#include <map_fragment>\ndiffuseColor.rgb *= mix(vec3(1.0), texture2D(detailMap, vNormalMapUv).rgb / vec3(0.61, 0.57, 0.49), 0.6);',
      );
  };
}

export class Sky {
  private readonly dome: Mesh<SphereGeometry, ShaderMaterial>;
  private readonly sun = new DirectionalLight();
  /** Dawne, niczym niezasłaniane światło z góry. Włączone tylko w nastroju "dawne". */
  private readonly oldFill = new HemisphereLight('#dbe6f0', '#99937f', 3.3);
  private readonly fog = new FogExp2(HORIZON, 0.0065);
  private readonly environments = new Map<MoodId, Texture>();
  private readonly shadowSize: number;
  private readonly shadowCell = new Vector2(NaN, NaN);

  private readonly scene: Scene;
  private readonly renderer: WebGLRenderer;

  constructor(scene: Scene, renderer: WebGLRenderer, lowPower: boolean) {
    this.scene = scene;
    this.renderer = renderer;
    scene.fog = this.fog;
    scene.add(this.oldFill);

    // Cień liczymy tylko w kwadracie wokół gracza. Na telefonie mniejszy i w niższej rozdzielczości.
    this.shadowSize = lowPower ? 24 : 42;
    const s = this.shadowSize;
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.setScalar(lowPower ? 1024 : 3072);
    this.sun.shadow.camera.left = this.sun.shadow.camera.bottom = -s;
    this.sun.shadow.camera.right = this.sun.shadow.camera.top = s;
    this.sun.shadow.camera.far = 160;
    this.sun.shadow.bias = -0.0001;
    this.sun.shadow.normalBias = 0.02;
    // nic w scenie się nie rusza, więc mapę cieni rysujemy tylko po przesunięciu kwadratu
    this.sun.shadow.autoUpdate = false;
    scene.add(this.sun, this.sun.target);

    this.dome = new Mesh(new SphereGeometry(400, 32, 16), skyMaterial());
    scene.add(this.dome);
  }

  /** Zmienia niebo, słońce, mgłę i sposób przeliczania jasności na ekran. Działa w trakcie spaceru. */
  setMood(id: MoodId): void {
    const { renderer, scene } = this;
    const uniforms = this.dome.material.uniforms;
    setBakedMood(id);
    this.oldFill.visible = id === 'dawne';
    if (id === 'dawne') {
      renderer.toneMapping = NeutralToneMapping;
      renderer.toneMappingExposure = 1.15;
      this.sun.color.set('#fff3e0');
      this.sun.intensity = 4.2;
      this.fog.color.copy(HORIZON);
      this.fog.density = 0.0065;
      uniforms.horizon.value.copy(HORIZON);
      uniforms.zenith.value.copy(ZENITH);
      uniforms.power.value = 0.6;
      uniforms.glow.value = 0.28;
      uniforms.clouds.value = 0;
      scene.environment = null;
      return;
    }
    const mood = MOODS[id];
    const { horizon, zenith } = skyColors(mood);
    renderer.toneMapping = AgXToneMapping;
    renderer.toneMappingExposure = mood.exposure;
    this.sun.color.setRGB(...(mood.sunColor as [number, number, number]));
    this.sun.intensity = mood.sun;
    this.fog.color.copy(horizon);
    this.fog.density = mood.fog;
    uniforms.horizon.value.copy(horizon);
    uniforms.zenith.value.copy(zenith);
    uniforms.power.value = mood.power;
    uniforms.glow.value = mood.glow;
    uniforms.clouds.value = mood.clouds;
    scene.environment = this.environment(id, horizon, zenith, mood.power);
  }

  /** Niebo jako źródło światła: ta sama formuła co na kopule, ale bez chmur i bez słońca (ono świeci osobno). */
  private environment(id: MoodId, horizon: Color, zenith: Color, power: number): Texture {
    let texture = this.environments.get(id);
    if (!texture) {
      const sky = new Scene();
      const material = skyMaterial();
      const u = material.uniforms;
      u.horizon.value.copy(horizon);
      u.zenith.value.copy(zenith);
      u.power.value = power;
      u.ground.value.copy(GROUND).multiplyScalar(horizon.g + zenith.g);
      u.groundAmount.value = 1;
      const dome = new Mesh(new SphereGeometry(50, 32, 32), material);
      sky.add(dome);
      const generator = new PMREMGenerator(this.renderer);
      texture = generator.fromScene(sky).texture;
      generator.dispose();
      dome.geometry.dispose();
      material.dispose();
      this.environments.set(id, texture);
    }
    return texture;
  }

  /** Mapa cieni zostanie narysowana od nowa w najbliższej klatce (np. po wczytaniu modelu). */
  redrawShadow(): void {
    this.sun.shadow.needsUpdate = true;
  }

  /** Słońce i kopuła nieba idą za graczem. */
  follow(p: Vector3): void {
    this.dome.position.copy(p);
    const grid = this.shadowSize / 8; // skok co kilka metrów
    const x = Math.round(p.x / grid) * grid;
    const z = Math.round(p.z / grid) * grid;
    if (x === this.shadowCell.x && z === this.shadowCell.y) return;
    this.shadowCell.set(x, z);
    // środek przesuwamy o całe piksele mapy cieni, więc krawędzie cieni nie drgają przy skoku
    const texel = (2 * this.shadowSize) / this.sun.shadow.mapSize.x;
    const target = this.sun.target.position.set(x, 3, z);
    for (const axis of [SUN_RIGHT, SUN_UP]) {
      const along = target.dot(axis);
      target.addScaledVector(axis, Math.round(along / texel) * texel - along);
    }
    this.sun.position.copy(SUN_DIRECTION).multiplyScalar(80).add(target);
    this.redrawShadow();
  }
}

function skyMaterial(): ShaderMaterial {
  return new ShaderMaterial({
    side: BackSide, depthWrite: false, fog: false,
    uniforms: {
      horizon: { value: new Color() }, zenith: { value: new Color() }, power: { value: 1 },
      ground: { value: new Color() }, groundAmount: { value: 0 },
      sun: { value: SUN_DIRECTION }, glow: { value: 0 }, clouds: { value: 0 },
    },
    vertexShader: /* glsl */ `
      varying vec3 vDir;
      void main() {
        vDir = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }`,
    fragmentShader: /* glsl */ `
      uniform vec3 horizon; uniform vec3 zenith; uniform vec3 ground; uniform vec3 sun;
      uniform float power; uniform float groundAmount; uniform float glow; uniform float clouds;
      varying vec3 vDir;
      float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      float noise(vec2 p) {
        vec2 i = floor(p), f = fract(p);
        f = f * f * (3.0 - 2.0 * f);
        return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + 1.0), f.x), f.y);
      }
      float cloud(vec2 p) {
        float v = 0.0, a = 0.5;
        for (int i = 0; i < 5; i++) { v += a * noise(p); p = p * 2.07 + 3.1; a *= 0.5; }
        return v;
      }
      void main() {
        vec3 d = normalize(vDir);
        vec3 c = mix(horizon, zenith, pow(clamp(d.y, 0.0, 1.0), power));
        float lit = pow(max(dot(d, sun), 0.0), 24.0);
        if (clouds > 0.0 && d.y > 0.0) {
          float n = cloud(d.xz / (d.y + 0.25) * 1.6);
          float cover = smoothstep(0.42, 0.68, n) * smoothstep(0.02, 0.25, d.y);
          vec3 bright = vec3(dot(horizon, vec3(0.3333))) * (1.35 - 0.5 * smoothstep(0.6, 0.85, n));
          c = mix(c, bright, cover * clouds);
        }
        c += vec3(1.0, 0.82, 0.55) * lit * glow;                       // poświata słońca
        c = mix(c, ground, groundAmount * smoothstep(0.02, -0.02, d.y));
        gl_FragColor = vec4(c, 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
}
