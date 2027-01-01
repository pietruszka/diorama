/**
 * Kolizje: jedna uproszczona siatka ("collision" z Blendera) i drzewo BVH, które pozwala
 * szybko pytać "co jest pod stopami?" i "czego dotyka kapsuła?".
 * Bez DOM, dlatego ten sam kod działa w przeglądarce i w teście scripts/check-walk.ts.
 */
import { BufferAttribute, BufferGeometry, DoubleSide, Line3, Mesh, Ray, Box3, Vector3 } from 'three';
import { MeshBVH, type ExtendedTriangle } from 'three-mesh-bvh';

/** Powierzchnia o większym nachyleniu niż ok. 50 stopni to ściana, nie podłoga. */
export const FLOOR_MIN_NORMAL_Y = Math.cos((50 * Math.PI) / 180);

export class CollisionWorld {
  private readonly bvh: MeshBVH;
  private readonly ray = new Ray(new Vector3(), new Vector3(0, -1, 0));
  private readonly sight = new Ray();
  private readonly box = new Box3();
  private readonly triPoint = new Vector3();
  private readonly capPoint = new Vector3();
  private readonly normal = new Vector3();

  constructor(geometry: BufferGeometry) {
    this.bvh = new MeshBVH(geometry);
  }

  /**
   * Po kompresji pozycje są zapisane jako liczby całkowite (np. Int16), a prawdziwą skalę trzyma
   * macierz obiektu. Najpierw przepisujemy je na zwykłe Float32 (getX/Y/Z rozkodowuje wartość),
   * a dopiero potem mnożymy przez macierz. Mnożenie w miejscu zaokrągliłoby wynik z powrotem do
   * liczb całkowitych i gracz spadałby pod teren.
   */
  static fromMesh(mesh: Mesh): CollisionWorld {
    mesh.updateWorldMatrix(true, false);
    const src = mesh.geometry.getAttribute('position');
    const out = new Float32Array(src.count * 3);
    const v = new Vector3();
    for (let i = 0; i < src.count; i++) {
      v.set(src.getX(i), src.getY(i), src.getZ(i)).applyMatrix4(mesh.matrixWorld).toArray(out, i * 3);
    }
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new BufferAttribute(out, 3));
    if (mesh.geometry.index) geometry.setIndex(Array.from(mesh.geometry.index.array));
    return new CollisionWorld(geometry);
  }

  /** Wysokość podłogi pod punktem (najwyżej maxDrop niżej) albo null. Strome zbocza pomija. */
  floorBelow(x: number, y: number, z: number, maxDrop = 60): number | null {
    this.ray.origin.set(x, y, z);
    const hit = this.bvh.raycastFirst(this.ray, DoubleSide, 0, maxDrop);
    if (!hit?.face || Math.abs(hit.face.normal.y) < FLOOR_MIN_NORMAL_Y) return null;
    return hit.point.y;
  }

  /** Czy między punktami stoi skała, kładka albo pień? */
  blocked(from: Vector3, to: Vector3): boolean {
    const length = this.sight.direction.subVectors(to, from).length();
    this.sight.origin.copy(from);
    this.sight.direction.divideScalar(length || 1);
    return this.bvh.raycastFirst(this.sight, DoubleSide, 0.05, length) !== null;
  }

  /** Wypycha kapsułę ze ścian, tylko w poziomie. Zwraca true, jeśli czegoś dotknęła. */
  pushOut(segment: Line3, radius: number): boolean {
    let touched = false;
    this.box.setFromPoints([segment.start, segment.end]).expandByScalar(radius);
    this.bvh.shapecast({
      intersectsBounds: (b) => b.intersectsBox(this.box),
      intersectsTriangle: (tri: ExtendedTriangle) => {
        tri.getNormal(this.normal);
        if (Math.abs(this.normal.y) > FLOOR_MIN_NORMAL_Y) return false; // podłogą zajmuje się raycast
        const distance = tri.closestPointToSegment(segment, this.triPoint, this.capPoint);
        if (distance >= radius) return false;
        const push = this.capPoint.sub(this.triPoint).setY(0);
        if (push.lengthSq() < 1e-10) push.copy(this.normal).setY(0);
        push.setLength(radius - distance);
        segment.start.add(push);
        segment.end.add(push);
        touched = true;
        return false; // szukamy dalej, kapsuła może dotykać kilku ścian naraz
      },
    });
    return touched;
  }
}
