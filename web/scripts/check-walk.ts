/**
 * Sprawdza bez przeglądarki, że z miejsca startu da się dojść do każdego punktu widokowego.
 * Używa prawdziwej siatki kolizji i prawdziwej fizyki gracza: rozlewa się po planszy krok po
 * kroku (BFS), a każdy krok to kilkanaście klatek chodzenia w jednym z czterech kierunków.
 */
import { fileURLToPath } from 'node:url';
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { MeshoptDecoder } from 'meshoptimizer';
import { BufferAttribute, BufferGeometry, Matrix4, Mesh } from 'three';
import { CollisionWorld } from '../src/collision.ts';
import { Player, RUN_SPEED } from '../src/player.ts';
import { START, VIEWPOINTS } from '../src/viewpoints.ts';

await MeshoptDecoder.ready;
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ 'meshopt.decoder': MeshoptDecoder });
const doc = await io.read(fileURLToPath(new URL('../public/model/diorama.glb', import.meta.url)));
const node = doc.getRoot().listNodes().find((n) => n.getName() === 'collision')!;
const primitive = node.getMesh()!.listPrimitives()[0];
const pos = primitive.getAttribute('POSITION')!;
const geometry = new BufferGeometry();
geometry.setAttribute('position', new BufferAttribute(pos.getArray()! as Float32Array, 3, pos.getNormalized()));
geometry.setIndex(Array.from(primitive.getIndices()!.getArray()!));
const mesh = new Mesh(geometry);
mesh.applyMatrix4(new Matrix4().fromArray(node.getWorldMatrix()));

const world = CollisionWorld.fromMesh(mesh);
const player = new Player(world);
const CELL = 0.6;
type Spot = [number, number, number];
const key = (x: number, y: number, z: number) => `${Math.round(x / CELL)},${Math.round(z / CELL)},${Math.round(y / 1.2)}`;

player.teleport(START.position.x, START.position.y, START.position.z);
const queue: Spot[] = [player.position.toArray() as Spot];
const seen = new Map<string, Spot>([[key(...queue[0]), queue[0]]]);
let lowest = Infinity;
player.wish.speed = RUN_SPEED;
while (queue.length) {
  const from = queue.shift()!;
  for (let i = 0; i < 4; i++) {
    player.teleport(...from);
    player.yaw = (i * Math.PI) / 2;
    player.wish.y = 1;
    for (let s = 0; s < 14; s++) player.step(1 / 60);
    const p = player.position.toArray() as Spot;
    lowest = Math.min(lowest, p[1]);
    const k = key(...p);
    if (!seen.has(k)) {
      seen.set(k, p);
      queue.push(p);
    }
  }
}

let ok = lowest > -1;
console.log(`Dostępnych miejsc: ${seen.size}, najniższy punkt: ${lowest.toFixed(2)} m`);
for (const v of VIEWPOINTS) {
  const { x, y, z } = v.position;
  const floor = world.floorBelow(x, y + 1, z);
  let best = Infinity;
  for (const s of seen.values()) if (Math.abs(s[1] - y) < 1.2) best = Math.min(best, Math.hypot(s[0] - x, s[2] - z));
  const good = best < 0.6 && floor !== null && Math.abs(floor - y) < 0.12;
  ok &&= good;
  console.log(`${good ? 'OK ' : 'ŹLE'} ${v.id.padEnd(15)} najbliżej ${best.toFixed(2)} m, podłoga ${floor?.toFixed(2)} (w danych ${y})`);
}
process.exit(ok ? 0 : 1);
