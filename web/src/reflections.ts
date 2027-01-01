/**
 * Lustro wody: prawdziwe odbicie skał i drzew w jednej, najważniejszej kałuży w kadrze. Tylko na komputerze.
 *
 * Scenę rysujemy drugi raz, z kamery odbitej pod taflą, do osobnego obrazka. Shader gruntu (rock.ts) bierze
 * z niego odbicie tam, gdzie woda leży na tej samej wysokości. Pozostałe kałuże odbijają samo niebo.
 * Gdy w kadrze nie ma wody, drugiego rysowania nie ma.
 */
import {
  Frustum, HalfFloatType, LinearFilter, LinearMipmapLinearFilter, Matrix4, type Object3D, PerspectiveCamera, Plane, type Scene, Sphere, Vector2, Vector3,
  Vector4, WebGLRenderTarget, type WebGLRenderer,
} from 'three';
import type { CollisionWorld } from './collision.ts';

/** Z scripts/optimize-model.mjs: wysokość tafli, pole w m2 i kilka punktów rozrzuconych po wodzie. */
export type Puddle = { y: number; area: number; points: [number, number][] };

/** Wspólne z shaderem gruntu. uMirrorOn = siła odbicia 0..1, uMirrorY = wysokość lustra. */
export const MIRROR = {
  uMirror: { value: null as WebGLRenderTarget['texture'] | null },
  uMirrorMatrix: { value: new Matrix4() },
  uMirrorY: { value: -1e3 },
  uMirrorOn: { value: 0 },
};

/** 1 = grunt z głębią (rock.ts). W lustrze 0: odbija się głównie skała i niebo, a głębia jest najdroższa. */
export const GROUND_DEPTH = { uGroundDepth: { value: 1 } };

const RANGE = 18;        // dalej woda zajmuje już tylko kilka pikseli
const NEAR_POINT = 0.9;  // promień wody wokół zapisanego punktu, m
const FADE = 5;          // ile razy na sekundę zdążyłoby się włączyć i zgasnąć
const CLIP_BIAS = 0.003;

export class WaterMirror {
  private readonly target = new WebGLRenderTarget(1, 1, {
    type: HalfFloatType, samples: 4, magFilter: LinearFilter, minFilter: LinearMipmapLinearFilter, generateMipmaps: true,
  });
  private readonly camera = new PerspectiveCamera();
  private readonly frustum = new Frustum();
  private readonly size = new Vector2();
  private readonly m = new Matrix4();
  private readonly a = new Vector3();
  private readonly b = new Vector3();
  private readonly sphere = new Sphere(new Vector3(), NEAR_POINT);
  private readonly plane = new Plane();
  private readonly clip = new Vector4();
  private current: Puddle | null = null;
  private wanted: Puddle | null = null;
  private sinceChoice = Infinity;
  /** Koszt ostatniego odbicia, do licznika ?debug. */
  cost = { calls: 0, triangles: 0 };

  private readonly renderer: WebGLRenderer;
  private readonly scene: Scene;
  private readonly puddles: Puddle[];
  private readonly world: CollisionWorld;

  constructor(renderer: WebGLRenderer, scene: Scene, puddles: Puddle[], world: CollisionWorld) {
    [this.renderer, this.scene, this.puddles, this.world] = [renderer, scene, puddles, world];
  }

  /**
   * Przygotowuje shadery lustra podczas wczytywania. Obrazek lustra ma inny zapis barw niż ekran, więc karta
   * graficzna potrzebuje osobnych shaderów. Bez tego spacer zamierał na prawie 2 sekundy przy pierwszej kałuży.
   */
  async prepare(camera: PerspectiveCamera): Promise<void> {
    if (!this.puddles.length) return;
    this.renderer.setRenderTarget(this.target);
    const compiled = this.renderer.compileAsync(this.scene, camera);
    this.renderer.setRenderTarget(null);
    await compiled;
    // jedno próbne rysowanie wszystkiego, także spoza kadru: część pracy karta odkłada do pierwszego użycia
    const culled: Object3D[] = [];
    this.scene.traverse((o) => { if (o.frustumCulled) culled.push(o); });
    for (const o of culled) o.frustumCulled = false;
    this.draw(camera, this.puddles[0].y);
    for (const o of culled) o.frustumCulled = true;
  }

  /** Wywołać tuż przed narysowaniem klatki. */
  update(camera: PerspectiveCamera, delta: number): void {
    camera.updateMatrixWorld();
    this.sinceChoice += delta;
    if (this.sinceChoice > 0.15) {
      this.sinceChoice = 0;
      this.wanted = this.choose(camera);
    }
    // zmiana kałuży: stare odbicie najpierw gaśnie, więc nic nie przeskakuje
    const on = MIRROR.uMirrorOn;
    const keep = this.wanted === this.current && this.current !== null;
    on.value = Math.min(1, Math.max(0, on.value + (keep ? 1 : -1) * FADE * delta));
    if (on.value === 0) this.current = this.wanted;
    this.cost = { calls: 0, triangles: 0 };
    if (this.current && on.value > 0 && camera.position.y > this.current.y + 0.05) this.draw(camera, this.current.y);
  }

  /** Najważniejsza kałuża: duża, blisko, w kadrze i niezasłonięta skałą. */
  private choose(camera: PerspectiveCamera): Puddle | null {
    this.frustum.setFromProjectionMatrix(this.m.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
    const eye = camera.position;
    let best: Puddle | null = null, bestScore = 0;
    for (const puddle of this.puddles) {
      if (puddle.y > eye.y - 0.1) continue;
      let score = 0;
      for (const [x, z] of puddle.points) {
        this.sphere.center.set(x, puddle.y, z);
        const d = this.sphere.center.distanceTo(eye);
        if (d > RANGE || !this.frustum.intersectsSphere(this.sphere)) continue;
        // siatka kolizji ma grunt co 0,5 m, więc celujemy trochę nad wodę
        if (this.world.blocked(eye, this.a.set(x, puddle.y + 0.3, z))) continue;
        score = Math.max(score, Math.min(puddle.area, 5) / Math.max(d, 1.5) ** 2);
      }
      if (puddle === this.current) score *= 1.4; // bez przewagi lustro skakałoby między równymi kałużami
      if (score > bestScore) [best, bestScore] = [puddle, score];
    }
    return best;
  }

  /** Jak Reflector z three.js, ale dla poziomej tafli i do naszego obrazka. */
  private draw(camera: PerspectiveCamera, y: number): void {
    const { renderer, target, a, b, clip } = this;
    renderer.getDrawingBufferSize(this.size).multiplyScalar(0.5).ceil();
    if (target.width !== this.size.x || target.height !== this.size.y) target.setSize(this.size.x, this.size.y);

    const mirror = this.camera;
    mirror.position.copy(camera.position).setY(2 * y - camera.position.y);
    camera.getWorldDirection(a);
    mirror.up.set(0, 1, 0).transformDirection(camera.matrixWorld);
    mirror.up.y *= -1;
    mirror.lookAt(b.copy(mirror.position).add(a.setY(-a.y)));
    mirror.far = camera.far;
    mirror.updateMatrixWorld();
    mirror.projectionMatrix.copy(camera.projectionMatrix);
    MIRROR.uMirrorMatrix.value.set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1)
      .multiply(mirror.projectionMatrix).multiply(mirror.matrixWorldInverse);

    // bliska płaszczyzna ucinania leży na tafli: to, co pod wodą, nie trafia do odbicia (Lengyel, oblique near plane)
    this.plane.setFromNormalAndCoplanarPoint(b.set(0, 1, 0), a.set(0, y, 0)).applyMatrix4(mirror.matrixWorldInverse);
    clip.set(this.plane.normal.x, this.plane.normal.y, this.plane.normal.z, this.plane.constant);
    const p = mirror.projectionMatrix.elements;
    const q = new Vector4((Math.sign(clip.x) + p[8]) / p[0], (Math.sign(clip.y) + p[9]) / p[5], -1, (1 + p[10]) / p[14]);
    clip.multiplyScalar(2 / clip.dot(q));
    [p[2], p[6], p[10], p[14]] = [clip.x, clip.y, clip.z + 1 - CLIP_BIAS, clip.w];

    // podczas rysowania lustra grunt nie może czytać obrazka, do którego sam jest rysowany
    const on = MIRROR.uMirrorOn.value;
    MIRROR.uMirrorOn.value = 0;
    MIRROR.uMirror.value = null;
    GROUND_DEPTH.uGroundDepth.value = 0;
    renderer.setRenderTarget(target);
    renderer.render(this.scene, mirror);
    renderer.setRenderTarget(null);
    this.cost = { calls: renderer.info.render.calls, triangles: renderer.info.render.triangles };
    MIRROR.uMirrorOn.value = on;
    GROUND_DEPTH.uGroundDepth.value = 1;
    MIRROR.uMirror.value = target.texture;
    MIRROR.uMirrorY.value = y;
  }
}
