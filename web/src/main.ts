/**
 * Punkt wejścia: składa moduły i prowadzi pętlę klatek.
 *
 *   wejście (input) -> fizyka (player) -> wyzwalacze (triggers) -> interfejs (ui) -> obraz
 */
import './style.css';
import { PCFShadowMap, PerspectiveCamera, Scene, Vector3, WebGLRenderer } from 'three';
import { Input, isTouchDevice } from './input.ts';
import { Life } from './life.ts';
import { Markers } from './markers.ts';
import { Player } from './player.ts';
import { WaterMirror } from './reflections.ts';
import { Sharpness } from './sharpness.ts';
import { TriggerSystem, type Vec3 } from './triggers.ts';
import { Ui } from './ui.ts';
import { START, VIEWPOINTS, type Viewpoint } from './viewpoints.ts';
import { loadWorld, Sky } from './world.ts';

type Mode = 'start' | 'walking' | 'reading' | 'paused';

const params = new URLSearchParams(location.search);
const debug = params.has('debug');
/** Prostszy shader skał, mniejsza mapa cieni. ?lekko włącza to także na komputerze, do porównań. */
const lowPower = isTouchDevice || params.has('lekko');
const canvas = document.querySelector<HTMLCanvasElement>('#scene')!;
// three.js sam tworzy obraz z przezroczystością, a wygładzane brzegi liści są w nim częściowo przezroczyste:
// prześwitywało przez nie tło strony i każdy listek miał jasną obwódkę. Dlatego kontekst tworzymy sami.
const context = canvas.getContext('webgl2', { alpha: false, antialias: true, stencil: false, powerPreference: 'high-performance' });
const renderer = new WebGLRenderer({ canvas, context: context ?? undefined, antialias: true, powerPreference: 'high-performance' });
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = PCFShadowMap;

const scene = new Scene();
const camera = new PerspectiveCamera(70, 1, 0.08, 500);
camera.rotation.order = 'YXZ'; // najpierw obrót w poziomie, potem w pionie: horyzont się nie przechyla

/** Zmniejsza liczbę pikseli, gdy brakuje płynności. ?ostro wyłącza to, do porównań i zdjęć. */
const sharpness = params.has('ostro') ? null : new Sharpness(resize);

function resize(): void {
  // ekrany telefonów mają gęstość 3x; rysowanie 9x więcej pikseli zabiłoby płynność
  renderer.setPixelRatio(Math.min(devicePixelRatio, isTouchDevice ? 1.5 : 2) * (sharpness?.scale ?? 1));
  renderer.setSize(innerWidth, innerHeight, false);
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
}
addEventListener('resize', resize);
resize();

async function main(): Promise<void> {
  const ui = new Ui(isTouchDevice);
  const sky = new Sky(scene, renderer, lowPower, params.get('nastroj') === 'dawne');
  // ?pokoj=nie zostawia nad ramą pochmurne niebo, do porównania
  const room = params.get('pokoj') === 'nie' || params.get('nastroj') === 'dawne' ? null : sky.showRoom();
  const [{ collision, puddles, debris, drips, water }] = await Promise.all([loadWorld(scene, lowPower, (r) => ui.progress(r)), room]).catch((error: unknown) => {
    ui.fail('Nie udało się wczytać modelu. Odśwież stronę.');
    throw error;
  });
  const player = new Player(collision);
  // ?lustro=nie wyłącza odbicia skał, do porównania obrazu i płynności
  const mirror = lowPower || params.get('lustro') === 'nie' ? null : new WaterMirror(renderer, scene, puddles, collision);
  // ?zycie=nie wyłącza owady, krople i opadające igły, do porównania płynności
  const life = params.get('zycie') === 'nie' ? null : new Life(scene, renderer, { collision, puddles, drips, water }, lowPower);
  const input = new Input(player, canvas);
  const markers = new Markers(scene, VIEWPOINTS);
  const triggers = new TriggerSystem(
    VIEWPOINTS.map((v) => ({
      id: v.id,
      center: v.position,
      shape: { kind: 'cylinder', radius: v.radius, halfHeight: 1.2 },
      look: v.lookCone ? { target: v.lookAt, coneAngleDeg: v.lookCone } : undefined,
    })),
  );

  const eye = new Vector3();
  const look = new Vector3();
  const ahead = new Vector3();

  /** Obrót potrzebny, żeby z punktu from patrzeć na to. */
  function anglesTo(from: Vec3, to: Vec3): { yaw: number; pitch: number } {
    const dx = to.x - from.x, dy = to.y - from.y, dz = to.z - from.z;
    return { yaw: Math.atan2(-dx, -dz), pitch: Math.atan2(dy, Math.hypot(dx, dz)) };
  }
  player.teleport(START.position.x, START.position.y, START.position.z);
  Object.assign(player, anglesTo(player.eye(eye), START.lookAt));

  // --- Stan gry ----------------------------------------------------------------------
  let mode: Mode = 'start';
  let nearby: Viewpoint | null = null; // w czyjej strefie stoimy
  let reading: Viewpoint | null = null;

  function setMode(next: Mode): void {
    mode = next;
    input.enabled = next === 'walking';
    if (next !== 'walking') input.reset();
    ui.showPrompt(next === 'walking' && nearby !== null);
  }

  /** Pointer lock chowa kursor i oddaje nam surowy ruch myszy. Wymaga kliknięcia lub klawisza. */
  function lockPointer(): void {
    if (isTouchDevice) return;
    // przeglądarka może odmówić (np. tuż po Esc), wtedy pokazujemy pauzę z przyciskiem
    Promise.resolve(canvas.requestPointerLock()).catch(pause);
  }

  function walk(): void {
    ui.hideStart();
    setMode('walking');
    lockPointer();
  }

  function pause(): void {
    if (mode !== 'walking') return;
    setMode('paused');
    ui.showStart(true);
  }

  function openCard(): void {
    if (mode !== 'walking' || !nearby) return;
    reading = nearby;
    setMode('reading'); // najpierw stan, potem zwolnienie kursora: inaczej włączyłaby się pauza
    document.exitPointerLock?.();
    markers.markVisited(reading.id);
    ui.showCard(reading);
  }

  function closeCard(): void {
    if (mode !== 'reading') return;
    reading = null;
    ui.hideCard();
    setMode('walking');
    lockPointer();
  }

  ui.onStart = walk;
  ui.onOpen = openCard;
  ui.onClose = closeCard;
  document.addEventListener('pointerlockchange', () => {
    if (!document.pointerLockElement) pause();
  });
  addEventListener('keydown', (e) => {
    if (e.repeat) return;
    if (e.code === 'KeyE') (mode === 'reading' ? closeCard : openCard)();
    else if (e.code === 'Escape') (mode === 'reading' ? closeCard : pause)();
  });
  document.addEventListener('visibilitychange', () => document.hidden && pause());

  // Tu spotykają się dwa niezależne moduły: wyzwalacz mówi "enter", a my pokazujemy podpowiedź
  triggers.subscribe(({ type, zone }) => {
    if (type === 'stay') return;
    if (type === 'enter') nearby = VIEWPOINTS.find((v) => v.id === zone.id)!;
    else if (nearby?.id === zone.id) nearby = null;
    ui.showPrompt(mode === 'walking' && nearby !== null);
  });

  // --- Pętla -------------------------------------------------------------------------
  const debugBox = document.querySelector<HTMLOutputElement>('#debug')!;
  debugBox.hidden = !debug;
  let previous = performance.now();
  let frames = 0;
  let fpsFrom = previous;
  let ready = false;
  let resultUntil = 0; // do tej chwili pole licznika pokazuje wynik pomiaru

  const draw = (now: number): void => {
    const delta = Math.min(Math.max(now - previous, 0) / 1000, 0.25);
    previous = now;
    if (ready) sharpness?.update(delta);

    input.apply();
    if (mode === 'walking') player.update(delta);
    if (reading) {
      // podczas czytania widok łagodnie obraca się w stronę tego, o czym mowa
      const target = anglesTo(player.eye(eye), reading.lookAt);
      const ease = 1 - Math.exp(-2.5 * delta);
      const turn = Math.atan2(Math.sin(target.yaw - player.yaw), Math.cos(target.yaw - player.yaw));
      player.yaw += turn * ease;
      player.pitch += (target.pitch - player.pitch) * ease;
    }

    camera.position.copy(player.eye(eye));
    camera.rotation.set(player.pitch, player.yaw, 0);
    if (mode === 'walking') triggers.update(player.position, eye, player.lookDirection(look));
    markers.update(now / 1000, delta);
    sky.follow(player.position);
    debris.update(camera.position);
    life?.update(camera.position, Math.min(delta, 0.05), camera.getWorldDirection(ahead));
    mirror?.update(camera, delta);
    renderer.render(scene, camera);

    frames++;
    if (debug && now > resultUntil && now - fpsFrom > 500) {
      const { x, y, z } = player.position;
      const { calls, triangles } = renderer.info.render;
      debugBox.textContent =
        `${Math.round((frames * 1000) / (now - fpsFrom))} FPS  ${calls} wywołań  ${Math.round(triangles / 1000)} tys. trójkątów` +
        `${mirror?.cost.calls ? `  + lustro ${mirror.cost.calls} / ${Math.round(mirror.cost.triangles / 1000)} tys.` : ''}\n` +
        `mapa ${(x + 60).toFixed(1)}, ${(z + 45).toFixed(1)}  wys. ${y.toFixed(2)}  ostrość ${Math.round((sharpness?.scale ?? 1) * 100)}%`;
      frames = 0;
      fpsFrom = now;
    }
  };
  renderer.setAnimationLoop(draw);

  // uchwyt do testów i zabawy w konsoli, tylko z ?debug
  if (debug) {
    let busy = false;
    const pomiar = async (): Promise<unknown> => {
      if (busy) return;
      busy = true;
      renderer.setAnimationLoop(null);
      const { measure } = await import('./perf.ts');
      const result = await measure(renderer, scene, camera, mirror, (text) => (debugBox.textContent = text));
      console.table(result);
      resultUntil = performance.now() + 30000;
      renderer.setAnimationLoop(draw);
      busy = false;
      return result;
    };
    addEventListener('keydown', (e) => void (e.code === 'KeyP' && !e.repeat && pomiar()));
    Object.assign(window, { pomiar });
  }
  if (debug) Object.assign(window, { diorama: { player, sky, scene, camera, mirror, life, debris, renderer, viewpoints: VIEWPOINTS, mode: () => mode } });
  await mirror?.prepare(camera);
  ui.ready();
  ready = true;
  frames = 0;
  fpsFrom = performance.now();
}

void main();
