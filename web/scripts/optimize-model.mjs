/**
 * Zmniejsza wynik/diorama.glb do web/public/model/diorama.glb.
 * Tekstury -> AVIF do 2048 px, siatki -> meshopt. Instancje i nazwa "collision" zostają.
 */
import { stat } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { Logger, NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS, EXTMeshGPUInstancing, EXTTextureAVIF } from '@gltf-transform/extensions';
import { dedup, meshopt, prune, textureCompress, weld } from '@gltf-transform/functions';
import { MeshoptEncoder, MeshoptDecoder } from 'meshoptimizer';
import sharp from 'sharp';

const ROCK_QUALITY = 62;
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

// Shader rzutuje fakturę skał ze współrzędnych świata, więc ściany nie potrzebują UV. Wierzchy mają
// tylko UV zdjęcia z góry (jako pierwsze), a kolory wierzchołków barwią tylko ściany.
const materials = Object.fromEntries(root.listMaterials().map((m) => [m.getName(), m]));
const { piaskowiec_sciany: walls, piaskowiec_wierzchy: tops } = materials;
for (const primitive of root.listMeshes().flatMap((m) => m.listPrimitives())) {
  if (primitive.getMaterial() === walls && primitive.getAttribute('_MASKI')) {
    primitive.setAttribute('TEXCOORD_0', null);
    primitive.setAttribute('TEXCOORD_1', null);
  }
  if (primitive.getMaterial() === tops) {
    primitive.setAttribute('TEXCOORD_0', primitive.getAttribute('TEXCOORD_1'));
    primitive.setAttribute('TEXCOORD_1', null);
    primitive.setAttribute('COLOR_0', null);
  }
}
tops.getBaseColorTextureInfo().setTexCoord(0);
tops.setNormalTexture(null);
// kałuże: potrzebny jest sam kształt
for (const primitive of root.listNodes().find((n) => n.getName() === 'kaluze').getMesh().listPrimitives()) {
  for (const name of primitive.listSemantics()) if (name !== 'POSITION') primitive.setAttribute(name, null);
}

// wypalone światło i maski: jeden bajt na wartość zamiast czterech (pierwiastek chroni ciemne odcienie)
let baked = 0;
for (const primitive of root.listMeshes().flatMap((m) => m.listPrimitives())) {
  for (const name of ['_SWIATLO', '_MASKI']) {
    const accessor = primitive.getAttribute(name);
    if (!accessor) continue;
    const bytes = Uint8Array.from(accessor.getArray(), (v) => Math.round(Math.min(Math.max(v, 0), 1) * 255));
    primitive.setAttribute(name, document.createAccessor().setType('VEC4').setNormalized(true).setArray(bytes).setBuffer(accessor.getBuffer()));
    baked++;
  }
}
if (baked < 5) throw new Error('W modelu brakuje wypalonego światła albo masek (blender/bake.py, blender/rocks.py)');

// Mapa normalnych skał: r i g to nachylenie, a w b (które da się odtworzyć) wkładamy wysokość.
// AVIF 4:4:4 zamiast WebP: WebP zapisuje barwę w połowie rozdzielczości, a tu barwa to właśnie nachylenie.
const rockNormal = walls.getNormalTexture();
const heights = fileURLToPath(new URL('../../build/tekstury/piaskowiec_wysokosc.png', import.meta.url));
const height = await sharp(heights).extractChannel(0).raw().toBuffer();
const packed = await sharp(rockNormal.getImage()).removeAlpha().raw().toBuffer({ resolveWithObject: true });
for (let i = 0; i < height.length; i++) packed.data[i * 3 + 2] = height[i];
rockNormal
  .setImage(await sharp(packed.data, { raw: packed.info }).avif({ quality: ROCK_QUALITY, chromaSubsampling: '4:4:4', effort: 6 }).toBuffer())
  .setMimeType('image/avif');
document.createExtension(EXTTextureAVIF).setRequired(true);

const OTHER_NORMAL = /^(?!piaskowiec)./;
// zdjęcie z góry mówi już tylko, gdzie rośnie mech i jak jasny jest kamień, więc może być małe
const photo = tops.getBaseColorTexture();
photo.setImage(await sharp(photo.getImage()).resize(1024).png().toBuffer()).setMimeType('image/png');

await document.transform(
  dedup(),
  prune({ keepLeaves: true, keepAttributes: true }),
  weld(),
  textureCompress({ encoder: sharp, targetFormat: 'avif', resize: [2048, 2048], quality: 50, slots: /^(?!normalTexture)/ }),
  textureCompress({ encoder: sharp, targetFormat: 'avif', resize: [512, 512], quality: 55, slots: /normalTexture/, pattern: OTHER_NORMAL }),
  meshopt({ encoder: MeshoptEncoder, level: 'high' }),
);
await io.write(output, document);

const mb = async (file) => `${((await stat(file)).size / 1e6).toFixed(2)} MB`;
const instanced = root.listNodes().filter((n) => n.getExtension(EXTMeshGPUInstancing.EXTENSION_NAME)).length;
const collision = root.listNodes().some((n) => n.getName() === 'collision');
console.log(`${await mb(input)} -> ${await mb(output)}, grup instancji: ${instanced}, collision: ${collision}`);
if (!instanced || !collision) throw new Error('Zgubione instancje albo obiekt "collision"');
