/** Świat: model z Blendera, niebo, światło i mgła. */
import {
  AgXToneMapping, BackSide, ClampToEdgeWrapping, Color, DirectionalLight, DoubleSide, FileLoader, FogExp2, HemisphereLight, InstancedMesh, LinearFilter, Mesh,
  MeshStandardMaterial,
  NeutralToneMapping, PMREMGenerator, RepeatWrapping, Scene, ShaderMaterial, SphereGeometry, SRGBColorSpace, TextureLoader, Vector2, Vector3,
  type Texture, type WebGLRenderer,
} from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { CollisionWorld } from './collision.ts';
import { Debris } from './debris.ts';
import { pencilMarks, patchFrame } from './frame.ts';
import { GROUND, MOOD, SUN_DIRECTION, isBaked, patchLight, skyColors, useGroundLight } from './light.ts';
import type { Drip, WaterMap } from './life.ts';
import type { Puddle } from './reflections.ts';
import { GROUND_SETS, patchGround, patchRock, type GroundMaps } from './rock.ts';

/** Kolory dawnego nieba, tylko do porównania. */
const HORIZON = new Color('#c9d6da');
const ZENITH = new Color('#5b8dbd');
/** Osie mapy cieni: w prawo i w górę, patrząc od strony słońca. */
const SUN_RIGHT = new Vector3(0, 1, 0).cross(SUN_DIRECTION).normalize();
const SUN_UP = SUN_DIRECTION.clone().cross(SUN_RIGHT);
/** Drobiazgi, które nie rzucają cienia (oszczędność). */
const NO_SHADOW = /^(paproc|trawa|borowka|szczawik|konwalijka|mech|siewka|grzyb|kamien|grunt|kamyk|odlamek|patyk|szyszka|korzen)/;

export async function loadWorld(scene: Scene, lowPower: boolean, onProgress: (ratio: number) => void): Promise<{ collision: CollisionWorld; puddles: Puddle[]; debris: Debris; drips: Drip[]; water: WaterMap }> {
  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  const url = `${import.meta.env.BASE_URL}model/diorama.glb`;
  const [gltf, floor, maps, puddles, drips] = await Promise.all([
    loader.loadAsync(url, (e) => e.total && onProgress(e.loaded / e.total)),
    new TextureLoader().loadAsync(`${import.meta.env.BASE_URL}model/dno.webp`), // woda i błoto, kępy i koleiny, ślady butów
    loadGroundMaps(lowPower),
    new FileLoader().setResponseType('json').loadAsync(`${import.meta.env.BASE_URL}model/kaluze.json`) as unknown as Promise<Puddle[]>,
    new FileLoader().setResponseType('json').loadAsync(`${import.meta.env.BASE_URL}model/krople.json`) as unknown as Promise<Drip[]>,
  ]);
  floor.flipY = false; // wiersz 0 = północ, jak na mapie
  floor.wrapS = floor.wrapT = ClampToEdgeWrapping;
  floor.generateMipmaps = false;
  floor.minFilter = LinearFilter;

  let collision: CollisionWorld | undefined;
  let ground: Mesh | undefined;
  const ready = new Set<string>(); // po uuid, nie po nazwie: wczytywanie modelu tworzy osobne kopie tego samego materiału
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
    if (ready.has(material.uuid)) return;
    for (const map of [material.map, material.normalMap]) if (map) map.anisotropy = 8;
    if (material.alphaTest > 0) makeFoliage(material);
    ready.add(material.uuid);
  });
  // po nazwie nie wystarczy: drobne kamienie mają materiał o tej samej nazwie co ściany, ale bez masek
  const masked = (name: string): MeshStandardMaterial | undefined =>
    meshes.map((m) => ({ material: m.material as MeshStandardMaterial, attributes: m.geometry.attributes }))
      .find((m) => m.material.name === name && '_maski' in m.attributes)?.material;
  const walls = masked('piaskowiec_sciany');
  const tops = masked('piaskowiec_wierzchy');
  if (!collision || !ground || !walls?.map || !walls.normalMap || !tops) throw new Error('Model jest niepełny');
  const { map: rock, normalMap: rockNormal } = walls;
  patchRock(walls, rock, rockNormal, false, lowPower);
  patchRock(tops, rock, rockNormal, true, lowPower);
  patchGround(ground.material as MeshStandardMaterial, floor, maps, rock, rockNormal, lowPower);
  const oak = meshes.find((m) => (m.material as MeshStandardMaterial).name === 'dab');
  if (!oak) throw new Error('Model jest niepełny');
  patchFrame(oak.material as MeshStandardMaterial);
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
      material.customProgramCacheKey = source.customProgramCacheKey;
      patchLight(material, baked);
      // skała rzuca cień także przednią stroną, inaczej przy jej stopie zostaje jasna kreska
      if (material.name.startsWith('piaskowiec')) material.shadowSide = DoubleSide;
      lit.set(key, material);
    }
    mesh.material = material;
  }
  // najdroższe na końcu: piksele zasłonięte skałą, drzewem albo kamykiem w ogóle się nie policzą
  ground.renderOrder = 1;
  useGroundLight(ground);
  scene.add(gltf.scene, pencilMarks(collision));
  const debris = new Debris(meshes);
  return { collision, puddles, debris, drips, water: readWater(floor.image as CanvasImageSource) };
}

/** Maska wody do czytania w JavaScripcie: górna część dno.webp, czerwony kanał (0,5 = brzeg). */
function readWater(image: CanvasImageSource): WaterMap {
  const width = 1200, height = 900;
  const canvas = new OffscreenCanvas(width, height);
  const context = canvas.getContext('2d', { willReadFrequently: true })!;
  context.drawImage(image, 0, 0);
  const { data } = context.getImageData(0, 0, width, height);
  return { width, height, level: Uint8Array.from({ length: width * height }, (_, i) => data[i * 4]) };
}

/** Skany piasku, błota, ściółki i żwiru. Telefon dostaje mniejsze pliki. */
async function loadGroundMaps(lowPower: boolean): Promise<GroundMaps> {
  const loader = new TextureLoader();
  const load = async (name: string, colour: boolean): Promise<Texture> => {
    const texture = await loader.loadAsync(`${import.meta.env.BASE_URL}model/ziemia/${name}${lowPower ? '-512' : ''}.avif`);
    texture.wrapS = texture.wrapT = RepeatWrapping;
    texture.anisotropy = lowPower ? 4 : 8;
    if (colour) texture.colorSpace = SRGBColorSpace;
    return texture;
  };
  const entries = GROUND_SETS.map(async (name) => [name, await Promise.all([load(`${name}-barwa`, true), load(`${name}-ksztalt`, false)])]);
  return Object.fromEntries(await Promise.all(entries)) as GroundMaps;
}

/**
 * Liście to płaskie kartki z teksturą. three.js odwraca normalną na ich tylnej stronie, przez co
 * połowa korony byłaby czarna. Wyłączamy to: obie strony świecą się tak, jak ustalił Blender.
 */
function makeFoliage(material: MeshStandardMaterial): void {
  material.alphaToCoverage = true; // wygładza brzegi wycięte przez alpha test
  material.onBeforeCompile = (shader) => {
    // na zmniejszonych kopiach tekstury cienkie listki robią się półprzezroczyste i alpha test by je wyciął:
    // w oddali rośliny rzedły i znikały. Im mniejsza kopia, tym bardziej podbijamy krycie.
    shader.fragmentShader = shader.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>
      vec2 texels = vMapUv * vec2(textureSize(map, 0));
      diffuseColor.a *= 1.0 + 0.18 * max(0.5 * log2(max(dot(dFdx(texels), dFdx(texels)), dot(dFdy(texels), dFdy(texels)))), 0.0);`,
    ).replace(
      '#include <normal_fragment_begin>',
      '#include <normal_fragment_begin>\nnormal = normalize( vNormal );',
    ).replace(
      // liść odbija niewiele nieba; pełny połysk kładł na paprociach i świerkach szarą mgiełkę
      '#include <lights_physical_fragment>',
      '#include <lights_physical_fragment>\nmaterial.specularColor *= 0.35;\nmaterial.specularColorBlended *= 0.35;',
    );
  };
}

export class Sky {
  private readonly dome: Mesh<SphereGeometry, ShaderMaterial>;
  private readonly sun = new DirectionalLight();
  private readonly shadowSize: number;
  private readonly shadowCell = new Vector2(NaN, NaN);

  constructor(scene: Scene, renderer: WebGLRenderer, lowPower: boolean, oldLight: boolean) {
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
    this.dome.renderOrder = 2; // za wszystkim, więc chmury liczą się tylko tam, gdzie widać niebo
    scene.add(this.dome);
    if (oldLight) this.useOldLight(scene, renderer);
    else this.useOvercast(scene, renderer);
  }

  /**
   * Zamiast nieba nieostry pokój (scripts/paint-room.mjs): diorama stoi na stole, a my jesteśmy w środku.
   * Światło i odbicia dalej liczą się z pochmurnego nieba, bo takie wypalił Blender.
   */
  async showRoom(): Promise<void> {
    const room = await new TextureLoader().loadAsync(`${import.meta.env.BASE_URL}model/pokoj.webp`);
    room.colorSpace = SRGBColorSpace;
    room.wrapS = RepeatWrapping;
    room.generateMipmaps = false; // na szwie panoramy karta wybrałaby najmniejszą kopię i powstałaby kreska
    room.minFilter = LinearFilter;
    this.dome.material.uniforms.room.value = room;
    this.dome.material.uniforms.roomAmount.value = 1;
  }

  /** Pochmurne niebo z lekką mgłą. Te same liczby (mood.json) posłużyły do wypalenia światła w Blenderze. */
  private useOvercast(scene: Scene, renderer: WebGLRenderer): void {
    const { horizon, zenith } = skyColors();
    renderer.toneMapping = AgXToneMapping;
    renderer.toneMappingExposure = MOOD.exposure;
    this.sun.color.setRGB(...(MOOD.sunColor as [number, number, number]));
    this.sun.intensity = MOOD.sun;
    scene.fog = new FogExp2(horizon, MOOD.fog); // mgła ma kolor nieba przy horyzoncie, więc brzeg planszy w niej znika
    const { uniforms } = this.dome.material;
    uniforms.horizon.value.copy(horizon);
    uniforms.zenith.value.copy(zenith);
    uniforms.power.value = MOOD.power;
    uniforms.glow.value = MOOD.glow;
    uniforms.clouds.value = MOOD.clouds;

    // to samo niebo, bez chmur i słońca, a z ciemną ziemią pod spodem, jako źródło światła i odbić
    const sky = new Scene();
    const material = skyMaterial();
    material.uniforms.horizon.value.copy(horizon);
    material.uniforms.zenith.value.copy(zenith);
    material.uniforms.power.value = MOOD.power;
    material.uniforms.ground.value.copy(GROUND).multiplyScalar(horizon.g + zenith.g);
    material.uniforms.groundAmount.value = 1;
    const dome = new Mesh(new SphereGeometry(50, 32, 32), material);
    sky.add(dome);
    const generator = new PMREMGenerator(renderer);
    scene.environment = generator.fromScene(sky).texture;
    generator.dispose();
    dome.geometry.dispose();
    material.dispose();
  }

  /** ?nastroj=dawne: oświetlenie sprzed zmian, tylko do porównań. Nic nie zasłania w nim światła z góry. */
  private useOldLight(scene: Scene, renderer: WebGLRenderer): void {
    renderer.toneMapping = NeutralToneMapping;
    renderer.toneMappingExposure = 1.15;
    this.sun.color.set('#fff3e0');
    this.sun.intensity = 4.2;
    scene.add(new HemisphereLight('#dbe6f0', '#99937f', 3.3));
    scene.fog = new FogExp2(HORIZON, 0.0065);
    const { uniforms } = this.dome.material;
    uniforms.horizon.value.copy(HORIZON);
    uniforms.zenith.value.copy(ZENITH);
    uniforms.power.value = 0.6;
    uniforms.glow.value = 0.28;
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
      room: { value: null }, roomAmount: { value: 0 },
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
      uniform sampler2D room; uniform float roomAmount;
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
        if (roomAmount > 0.0) {
          vec3 wall = texture2D(room, vec2(atan(d.x, -d.z) / 6.2831853 + 0.5, asin(clamp(d.y, -1.0, 1.0)) / 3.14159265 + 0.5)).rgb;
          wall *= 0.8 + 0.5 * smoothstep(0.75, 1.0, wall.b);              // okno i lampa świecą mocniej niż ściana
          wall += (hash(gl_FragCoord.xy) - 0.5) / 160.0;                  // ziarno zamiast pasków na gładkiej ścianie
          float mist = 0.55 * exp(-max(d.y, 0.0) * 5.0);                  // mgła z dioramy wystaje trochę ponad ramę
          c = mix(c, mix(wall, horizon, mist), roomAmount);
        }
        c = mix(c, ground, groundAmount * smoothstep(0.02, -0.02, d.y));
        gl_FragColor = vec4(c, 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
}
