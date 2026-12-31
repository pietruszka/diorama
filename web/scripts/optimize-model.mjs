/**
 * Zmniejsza wynik/diorama.glb do web/public/model/diorama.glb.
 * Tekstury -> WebP do 2048 px, siatki -> meshopt. Instancje i nazwa "collision" zostają.
 */
import { stat } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { Logger, NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS, EXTMeshGPUInstancing } from '@gltf-transform/extensions';
import { dedup, meshopt, prune, textureCompress, weld } from '@gltf-transform/functions';
import { MeshoptEncoder, MeshoptDecoder } from 'meshoptimizer';
import sharp from 'sharp';

const input = fileURLToPath(new URL('../../wynik/diorama.glb', import.meta.url));
const output = fileURLToPath(new URL('../public/model/diorama.glb', import.meta.url));

await MeshoptEncoder.ready;
await MeshoptDecoder.ready;
const io = new NodeIO()
  .registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({ 'meshopt.encoder': MeshoptEncoder, 'meshopt.decoder': MeshoptDecoder });
const document = await io.read(input);
document.setLogger(new Logger(Logger.Verbosity.ERROR));
const root = document.getRoot();

// kolizji wystarczą same pozycje: bez normalnych, UV i kolorów
for (const primitive of root.listNodes().find((n) => n.getName() === 'collision').getMesh().listPrimitives()) {
  for (const name of primitive.listSemantics()) if (name !== 'POSITION') primitive.setAttribute(name, null);
}

// zdjęcie z góry leży tylko na wierzchach, a kolory wierzchołków barwią tylko ściany
for (const primitive of root.listMeshes().flatMap((m) => m.listPrimitives())) {
  const name = primitive.getMaterial()?.getName();
  if (name === 'piaskowiec_sciany') primitive.setAttribute('TEXCOORD_1', null);
  if (name === 'piaskowiec_wierzchy') primitive.setAttribute('COLOR_0', null);
}

// wypalone światło: jeden bajt na wartość zamiast czterech (pierwiastek chroni ciemne odcienie)
let baked = 0;
for (const primitive of root.listMeshes().flatMap((m) => m.listPrimitives())) {
  for (const name of ['_SWIATLO_A', '_SWIATLO_B']) {
    const accessor = primitive.getAttribute(name);
    if (!accessor) continue;
    const bytes = Uint8Array.from(accessor.getArray(), (v) => Math.round(Math.min(Math.max(v, 0), 1) * 255));
    // widok nieba jest w obu taki sam, więc w B zostaje stała, która nic nie waży
    if (name === '_SWIATLO_B') for (let i = 3; i < bytes.length; i += 4) bytes[i] = 255;
    primitive.setAttribute(name, document.createAccessor().setType('VEC4').setNormalized(true).setArray(bytes).setBuffer(accessor.getBuffer()));
    baked++;
  }
}
if (!baked) throw new Error('W modelu brakuje wypalonego światła (blender/bake.py)');

const ROCK_NORMAL = /^piaskowiec.*normal/;
const OTHER_NORMAL = /^(?!piaskowiec)./;
await document.transform(
  dedup(),
  prune({ keepLeaves: true, keepAttributes: true }),
  weld(),
  textureCompress({ encoder: sharp, targetFormat: 'webp', resize: [2048, 2048], quality: 68, slots: /^(?!normalTexture)/ }),
  // mapa normalnych skał niesie całą fakturę kamienia: mocna kompresja spłaszczała ją o połowę
  textureCompress({ encoder: sharp, targetFormat: 'webp', resize: [1024, 1024], quality: 90, slots: /normalTexture/, pattern: ROCK_NORMAL }),
  textureCompress({ encoder: sharp, targetFormat: 'webp', resize: [512, 512], quality: 72, slots: /normalTexture/, pattern: OTHER_NORMAL }),
  meshopt({ encoder: MeshoptEncoder, level: 'high' }),
);
await io.write(output, document);

const mb = async (file) => `${((await stat(file)).size / 1e6).toFixed(2)} MB`;
const instanced = root.listNodes().filter((n) => n.getExtension(EXTMeshGPUInstancing.EXTENSION_NAME)).length;
const collision = root.listNodes().some((n) => n.getName() === 'collision');
console.log(`${await mb(input)} -> ${await mb(output)}, grup instancji: ${instanced}, collision: ${collision}`);
if (!instanced || !collision) throw new Error('Zgubione instancje albo obiekt "collision"');
