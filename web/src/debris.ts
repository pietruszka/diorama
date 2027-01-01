/**
 * Drobiazgi na gruncie (patyki, szyszki, kamyki): własny odcień każdej sztuki i rysowanie tylko tych, które widać.
 *
 * Model w Blenderze jest wspólny dla wielu sztuk. Odcień wynika z położenia, więc po odświeżeniu strony jest taki sam.
 * Szyszka oddalona o 20 m ma na ekranie kilka pikseli, a kosztuje tyle samo co bliska, dlatego dalekich nie rysujemy.
 */
import { Color, type InstancedMesh, Matrix4, Vector3 } from 'three';

const DEBRIS = /^(patyk|szyszka|kamyk|odlamek)/;
const WOOD = /^(patyk|szyszka)/;
const REACH = 110;      // zasięg w długościach przedmiotu (szyszka 17 cm: 20 m, patyk 0,8 m: prawie cała plansza)
const SHRINK = 0.15;    // na ostatnich 15% zasięgu maleje, żeby nie znikał nagle
const STEP = 1;         // co ile metrów marszu przeliczamy listę

type Group = { mesh: InstancedMesh; matrices: Float32Array; colours: Float32Array; centres: Float32Array; reach: Float32Array };

const nameOf = (mesh: InstancedMesh): string => (DEBRIS.test(mesh.name) ? mesh.name : mesh.parent?.name ?? '');
export const isDebris = (mesh: InstancedMesh): boolean => DEBRIS.test(nameOf(mesh));

export class Debris {
  private readonly groups: Group[];
  private readonly last = new Vector3(Infinity, 0, 0);

  constructor(meshes: InstancedMesh[]) {
    this.groups = meshes.map(prepare);
  }

  /** Przepisuje na początek bufora tylko bliskie sztuki. Przy 5 tys. przedmiotów to ułamek milisekundy. */
  update(eye: Vector3): void {
    if (this.last.distanceTo(eye) < STEP) return;
    this.last.copy(eye);
    for (const { mesh, matrices, colours, centres, reach } of this.groups) {
      const to = mesh.instanceMatrix.array as Float32Array;
      const tint = mesh.instanceColor!.array as Float32Array;
      let n = 0;
      for (let i = 0; i < reach.length; i++) {
        const d = Math.hypot(centres[i * 3] - eye.x, centres[i * 3 + 1] - eye.y, centres[i * 3 + 2] - eye.z) / reach[i];
        if (d >= 1) continue;
        const size = Math.min(1, (1 - d) / SHRINK);
        for (let k = 0; k < 16; k++) to[n * 16 + k] = matrices[i * 16 + k] * (k < 12 ? size : 1);
        for (let k = 0; k < 3; k++) tint[n * 3 + k] = colours[i * 3 + k];
        n++;
      }
      mesh.count = n;
      mesh.visible = n > 0;
      mesh.instanceMatrix.needsUpdate = true;
      mesh.instanceColor!.needsUpdate = true;
    }
  }
}

function prepare(mesh: InstancedMesh): Group {
  const n = mesh.count;
  const wood = WOOD.test(nameOf(mesh));
  const matrices = Float32Array.from(mesh.instanceMatrix.array);
  const centres = new Float32Array(n * 3);
  const reach = new Float32Array(n);
  const m = new Matrix4(), p = new Vector3(), colour = new Color();
  mesh.geometry.computeBoundingSphere();
  for (let i = 0; i < n; i++) {
    mesh.getMatrixAt(i, m);
    m.premultiply(mesh.matrixWorld);
    p.setFromMatrixPosition(m).toArray(centres, i * 3);
    reach[i] = REACH * 2 * mesh.geometry.boundingSphere!.radius * m.getMaxScaleOnAxis();
    const [a, b, c] = [random(p.x, p.z), random(p.z, p.x + 7), random(p.x + 3, p.z + 11)];
    // jasność mocno, barwa lekko; co ósmy kawałek drewna leży tu od dawna: zzieleniał albo zszarzał
    const light = wood ? 0.65 + 0.7 * a : 0.75 + 0.5 * a;
    const warm = (b - 0.5) * (wood ? 0.3 : 0.16);
    colour.setRGB(light * (1 + warm), light, light * (1 - warm));
    if (wood && c < 0.07) colour.setRGB(light * 0.72, light * 0.95, light * 0.6);
    else if (wood && c < 0.14) colour.setRGB(light * 0.95, light, light * 1.05);
    mesh.setColorAt(i, colour);
  }
  return { mesh, matrices, colours: Float32Array.from(mesh.instanceColor!.array), centres, reach };
}

/** Liczba 0..1 zależna tylko od położenia. */
function random(x: number, z: number): number {
  const v = Math.sin(x * 127.1 + z * 311.7) * 43758.5453;
  return v - Math.floor(v);
}
