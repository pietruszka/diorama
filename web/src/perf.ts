/**
 * Pomiar kosztu części sceny, tylko z ?debug (klawisz P albo diorama.pomiar() w konsoli).
 *
 * Licznik FPS mówi, że jest wolno, ale nie dlaczego. Tutaj rysujemy ten sam kadr wiele razy, za każdym razem bez
 * jednej części, i czekamy, aż karta graficzna skończy (readPixels). Różnica to koszt tej części w milisekundach.
 * 60 klatek na sekundę wymaga zmieszczenia całości w 16,7 ms.
 */
import { MathUtils, type Object3D, type PerspectiveCamera, type Scene, type WebGLRenderer } from 'three';
import { MIRROR, type WaterMirror } from './reflections.ts';

const FRAMES = 14;
/** Grupy po nazwie obiektu albo jego rodzica. */
const PARTS: [string, RegExp][] = [
  ['grunt', /^grunt/],
  ['skały', /^skaly/],
  ['korony drzew', /^(swierk|sosna|lisciaste)\d_1/],
  ['pnie', /^(swierk|sosna|lisciaste)\d_0/],
  ['runo', /^(paproc|trawa|borowka|szczawik|konwalijka|mech|siewka|grzyb)/],
  ['drobiazgi', /^(patyk|szyszka|kamyk|odlamek|kamien|korzen)/],
  ['kładka, ławki, rama', /^(kladka|lawki|rama)/],
  ['drobne życie', /^zycie/],
];

export type Measurement = { part: string; ms: number; saves: number };

export async function measure(
  renderer: WebGLRenderer, scene: Scene, camera: PerspectiveCamera, mirror: WaterMirror | null, show: (text: string) => void,
): Promise<Measurement[]> {
  const gl = renderer.getContext();
  const pixel = new Uint8Array(4);
  const pause = (): Promise<void> => new Promise((done) => setTimeout(done, 30));

  /** Mediana czasu jednej klatki razem z czekaniem na kartę graficzną. */
  const frame = (withMirror: boolean): number => {
    const times: number[] = [];
    for (let i = 0; i < FRAMES; i++) {
      const start = performance.now();
      if (withMirror) mirror!.update(camera, 0.2);
      renderer.render(scene, camera);
      gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
      if (i > 2) times.push(performance.now() - start); // pierwsze klatki po zmianie bywają dłuższe
    }
    return times.sort((a, b) => a - b)[times.length >> 1];
  };

  const objects = (pattern: RegExp): Object3D[] => {
    const found: Object3D[] = [];
    scene.traverse((o) => {
      if (o.visible && 'geometry' in o && (pattern.test(o.name) || pattern.test(o.parent?.name ?? ''))) found.push(o);
    });
    return found;
  };

  const hasMirror = mirror !== null;
  const on = MIRROR.uMirrorOn.value;
  show('Mierzę, nie ruszaj myszą…');
  await pause();
  const all = frame(hasMirror);
  const result: Measurement[] = [{ part: 'cały kadr', ms: all, saves: 0 }];
  const add = (part: string, ms: number): void => void result.push({ part, ms, saves: all - ms });

  if (hasMirror) {
    await pause();
    MIRROR.uMirrorOn.value = 0;
    add('lustro wody', frame(false));
    MIRROR.uMirrorOn.value = on;
  }
  for (const [part, pattern] of PARTS) {
    const hidden = objects(pattern);
    if (!hidden.length) continue;
    await pause();
    for (const o of hidden) o.visible = false;
    add(part, frame(hasMirror));
    for (const o of hidden) o.visible = true;
  }
  await pause();
  const ratio = renderer.getPixelRatio();
  renderer.setPixelRatio(ratio / 2);
  add('3/4 pikseli (połowa rozdzielczości)', frame(hasMirror));
  renderer.setPixelRatio(ratio);

  const { width, height } = renderer.domElement;
  const round = (v: number): string => MathUtils.clamp(v, -99, 9999).toFixed(1).padStart(6);
  const [whole, ...parts] = result;
  show([
    `Kadr ${width} x ${height}: ${round(whole.ms).trim()} ms, czyli najwyżej ${Math.round(1000 / whole.ms)} FPS (60 FPS = 16,7 ms)`,
    'Ile ms mniej bez:',
    ...parts.sort((a, b) => b.saves - a.saves).map((p) => `${round(p.saves)}  ${p.part}`),
    'P = jeszcze raz',
  ].join('\n'));
  return result;
}
