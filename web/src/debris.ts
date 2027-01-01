/**
 * Drobiazgi na gruncie (patyki, szyszki, kamyki) i runo: własny odcień każdej sztuki i rysowanie tylko tych, które widać.
 *
 * Model w Blenderze jest wspólny dla wielu sztuk. Odcień wynika z położenia, więc po odświeżeniu strony jest taki sam.
 * Rośliny i szyszki mają drugą, uproszczoną siatkę (<nazwa>_daleko), którą podmieniamy w pewnej odległości.
 * Szyszka oddalona o 20 m ma na ekranie kilka pikseli, a kosztuje tyle samo co bliska, dlatego dalekich nie rysujemy.
 */
import { Color, InstancedBufferAttribute, InstancedMesh, Matrix4, type Mesh, Vector3 } from 'three';

const PLANT = /^(paproc|trawa|borowka|szczawik|konwalijka|mech|siewka|grzyb)/;
const DEBRIS = new RegExp(`^(patyk|szyszka|kamyk|odlamek)|${PLANT.source}`);
const WOOD = /^(patyk|szyszka)/;
const REACH = 110;      // zasięg w długościach przedmiotu (szyszka 17 cm: 20 m, patyk 0,8 m: prawie cała plansza)
const PLANTS = 0.75;    // kępa jest szersza od patyka, więc wystarczy bliżej (paproć 1 m: ponad 80 m, trawa 30 cm: 30 m)
const STONES = 2.4;     // kamyki są małe, ale jasne i z 3 m było widać, jak się pojawiają; mają mało trójkątów, więc sięgają dalej
const SHRINK = 0.15;    // na ostatnich 15% zasięgu maleje, żeby nie znikał nagle
const SIMPLE = 0.2;     // od tej części zasięgu uproszczona siatka (borówka: ok. 12 m), ale nie bliżej niż:
const CLOSEST = 7;      // metrów (małe kępki mchu, siewki i szyszki)
const STEP = 1;         // co ile metrów marszu przeliczamy listę
const PER_FRAME = 4;    // tyle modeli na klatkę: wszystkie naraz wydłużały co którąś klatkę o 3 ms
const JUMP = 5;         // po takim skoku (start, teleport) przeliczamy wszystko od razu

const FAR = '_daleko';

type Group = { mesh: InstancedMesh; far: InstancedMesh | null; matrices: Float32Array; colours: Float32Array; centres: Float32Array; reach: Float32Array; last: Vector3 };

const nameOf = (mesh: InstancedMesh): string => (DEBRIS.test(mesh.name) ? mesh.name : mesh.parent?.name ?? '');
export const isDebris = (mesh: InstancedMesh): boolean => DEBRIS.test(nameOf(mesh));

export class Debris {
  private readonly groups: Group[];
  private next = 0;

  constructor(meshes: Mesh[]) {
    const simple = new Map(meshes.filter((m) => m.name.endsWith(FAR)).map((m) => [m.name.slice(0, -FAR.length), m]));
    this.groups = meshes.filter((m): m is InstancedMesh => m instanceof InstancedMesh && isDebris(m)).map((mesh) => {
      const shape = simple.get(nameOf(mesh).replace('_grupa', ''));
      return prepare(mesh, shape ? shape.geometry : null);
    });
    for (const mesh of simple.values()) mesh.removeFromParent(); // był potrzebny tylko kształt
  }

  /** Przepisuje na początek bufora tylko bliskie sztuki. Przy 5 tys. przedmiotów to ułamek milisekundy. */
  update(eye: Vector3): void {
    let left = PER_FRAME;
    for (let g = 0; g < this.groups.length; g++) {
      const index = (this.next + g) % this.groups.length;
      const { mesh, far, matrices, colours, centres, reach, last } = this.groups[index];
      const moved = last.distanceTo(eye);
      if (moved < STEP || (left <= 0 && moved < JUMP)) continue;
      if (--left === 0) this.next = index + 1;
      last.copy(eye);
      const near = target(mesh), simple = far && target(far);
      for (let i = 0; i < reach.length; i++) {
        const d = Math.hypot(centres[i * 3] - eye.x, centres[i * 3 + 1] - eye.y, centres[i * 3 + 2] - eye.z) / reach[i];
        if (d >= 1) continue;
        const size = Math.min(1, (1 - d) / SHRINK);
        const use = simple && d > SIMPLE && d * reach[i] > CLOSEST ? simple : near;
        const { to, tint, n } = use;
        for (let k = 0; k < 16; k++) to[n * 16 + k] = matrices[i * 16 + k] * (k < 12 ? size : 1);
        for (let k = 0; k < 3; k++) tint[n * 3 + k] = colours[i * 3 + k];
        use.n++;
      }
      finish(mesh, near.n);
      if (simple) finish(far!, simple.n);
    }
  }
}

const target = (mesh: InstancedMesh): { to: Float32Array; tint: Float32Array; n: number } =>
  ({ to: mesh.instanceMatrix.array as Float32Array, tint: mesh.instanceColor!.array as Float32Array, n: 0 });

function finish(mesh: InstancedMesh, count: number): void {
  mesh.count = count;
  mesh.visible = count > 0;
  mesh.instanceMatrix.needsUpdate = true;
  mesh.instanceColor!.needsUpdate = true;
}

function prepare(mesh: InstancedMesh, simple: InstancedMesh['geometry'] | null): Group {
  const n = mesh.count;
  const wood = WOOD.test(nameOf(mesh)), plant = PLANT.test(nameOf(mesh));
  const matrices = Float32Array.from(mesh.instanceMatrix.array);
  const centres = new Float32Array(n * 3);
  const reach = new Float32Array(n);
  const m = new Matrix4(), p = new Vector3(), colour = new Color();
  mesh.geometry.computeBoundingSphere();
  for (let i = 0; i < n; i++) {
    mesh.getMatrixAt(i, m);
    m.premultiply(mesh.matrixWorld);
    p.setFromMatrixPosition(m).toArray(centres, i * 3);
    reach[i] = REACH * (wood ? 1 : plant ? PLANTS : STONES) * 2 * mesh.geometry.boundingSphere!.radius * m.getMaxScaleOnAxis();
    const [a, b, c] = [random(p.x, p.z), random(p.z, p.x + 7), random(p.x + 3, p.z + 11)];
    // jasność mocno, barwa lekko; co ósmy kawałek drewna leży tu od dawna: zzieleniał albo zszarzał
    const light = wood ? 0.65 + 0.7 * a : 0.75 + 0.5 * a;
    const warm = (b - 0.5) * (wood ? 0.3 : 0.16);
    colour.setRGB(light * (1 + warm), light, light * (1 - warm));
    if (wood && c < 0.07) colour.setRGB(light * 0.72, light * 0.95, light * 0.6);
    else if (wood && c < 0.14) colour.setRGB(light * 0.95, light, light * 1.05);
    // sąsiednie rośliny różnią się trochę: jedna żółtsza, druga ciemniejsza
    if (plant) colour.setRGB((0.8 + 0.4 * a) * (1 + 0.35 * (b - 0.35)), 0.8 + 0.4 * a, (0.8 + 0.4 * a) * (1 - 0.4 * c));
    mesh.setColorAt(i, colour);
  }
  let far: InstancedMesh | null = null;
  if (simple) {
    far = new InstancedMesh(simple, mesh.material, n);
    far.name = nameOf(mesh) + FAR;
    far.instanceColor = new InstancedBufferAttribute(new Float32Array(n * 3), 3);
    far.receiveShadow = mesh.receiveShadow;
    far.boundingSphere = mesh.boundingSphere;
    far.visible = false;
    far.position.copy(mesh.position);
    far.quaternion.copy(mesh.quaternion);
    far.scale.copy(mesh.scale);
    mesh.parent!.add(far);
  }
  return { mesh, far, matrices, colours: Float32Array.from(mesh.instanceColor!.array), centres, reach, last: new Vector3(Infinity, 0, 0) };
}

/** Liczba 0..1 zależna tylko od położenia. */
function random(x: number, z: number): number {
  const v = Math.sin(x * 127.1 + z * 311.7) * 43758.5453;
  return v - Math.floor(v);
}
