/** Świat: model z Blendera, niebo, światło i mgła. */
import {
  BackSide, Color, DirectionalLight, FogExp2, HemisphereLight, InstancedMesh, Mesh, MeshStandardMaterial,
  Scene, ShaderMaterial, SphereGeometry, Texture, Vector2, Vector3,
} from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { CollisionWorld } from './collision.ts';

const HORIZON = new Color('#c9d6da');
const ZENITH = new Color('#5b8dbd');
const SUN_DIRECTION = new Vector3(-0.42, 0.72, 0.5).normalize();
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
  const materials = new Map<string, MeshStandardMaterial>();
  gltf.scene.updateMatrixWorld(true);
  gltf.scene.traverse((object) => {
    if (!(object instanceof Mesh)) return;
    if (object.name === 'collision') {
      collision = CollisionWorld.fromMesh(object);
      object.visible = false;
      return;
    }
    const material = object.material as MeshStandardMaterial;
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
  private readonly dome: Mesh;
  private readonly sun = new DirectionalLight('#fff3e0', 4.2);
  private readonly shadowSize: number;
  private readonly shadowCell = new Vector2(NaN, NaN);

  constructor(scene: Scene, lowPower: boolean) {
    scene.fog = new FogExp2(HORIZON, 0.0065);
    scene.add(new HemisphereLight('#dbe6f0', '#99937f', 3.3));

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

    this.dome = new Mesh(
      new SphereGeometry(400, 32, 16),
      new ShaderMaterial({
        side: BackSide, depthWrite: false, fog: false,
        uniforms: { horizon: { value: HORIZON }, zenith: { value: ZENITH }, sun: { value: SUN_DIRECTION } },
        vertexShader: /* glsl */ `
          varying vec3 vDir;
          void main() {
            vDir = position;
            gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
          }`,
        fragmentShader: /* glsl */ `
          uniform vec3 horizon; uniform vec3 zenith; uniform vec3 sun;
          varying vec3 vDir;
          void main() {
            vec3 d = normalize(vDir);
            vec3 c = mix(horizon, zenith, pow(clamp(d.y, 0.0, 1.0), 0.6));
            c += vec3(1.0, 0.82, 0.55) * pow(max(dot(d, sun), 0.0), 24.0) * 0.28;   // poświata słońca
            gl_FragColor = vec4(c, 1.0);
            #include <tonemapping_fragment>
            #include <colorspace_fragment>
          }`,
      }),
    );
    scene.add(this.dome);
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
