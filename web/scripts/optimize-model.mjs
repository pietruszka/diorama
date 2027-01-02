/**
 * Zmniejsza wynik/diorama.glb do web/public/model/diorama.glb.
 * Maski gruntu (blender/floor.py: dno, formy, slady) -> web/public/model/dno.webp, jedna pod drugą, bezstratnie.
 * Lista kałuż (wysokość tafli, pole, punkty na wodzie) -> web/public/model/kaluze.json, dla lustra wody.
 * Miejsca kapania spod okapów (blender/drips.py) -> web/public/model/krople.json.
 * Tekstury -> AVIF do 2048 px, siatki -> meshopt. Instancje i nazwa "collision" zostają.
 */
import { copyFile, stat, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { Logger, NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS, EXTMeshGPUInstancing, EXTTextureAVIF } from '@gltf-transform/extensions';
import { dedup, meshopt, prune, textureCompress, weld } from '@gltf-transform/functions';
import { MeshoptEncoder, MeshoptDecoder, MeshoptSimplifier } from 'meshoptimizer';
import sharp from 'sharp';

const ROCK_QUALITY = 62;
// próbny model: DIORAMA_WYNIK=build/proba (tak samo jak w blender/build.sh, ścieżka od katalogu repozytorium)
const trial = process.env.DIORAMA_WYNIK;
const result = new URL(trial ? `../../${trial}/` : '../../wynik/', import.meta.url);
const textures = trial ? new URL('tekstury/', result) : new URL('../../build/tekstury/', import.meta.url);
const input = fileURLToPath(new URL('diorama.glb', result));
const output = fileURLToPath(new URL('../public/model/diorama.glb', import.meta.url));

await MeshoptEncoder.ready;
await MeshoptDecoder.ready;
await MeshoptSimplifier.ready;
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
// grunt ma w przeglądarce własne skany (scripts/pack-ground.mjs)
materials.grunt.setBaseColorTexture(null).setNormalTexture(null);
// dąb ramy rysuje shader (src/frame.ts), więc rama nie potrzebuje tekstur, UV ani kolorów
materials.dab.setBaseColorTexture(null).setNormalTexture(null);
for (const primitive of root.listMeshes().flatMap((m) => m.listPrimitives())) {
  if (primitive.getMaterial() === materials.dab) for (const name of ['TEXCOORD_0', 'COLOR_0']) primitive.setAttribute(name, null);
}
const mask = fileURLToPath(new URL('dno.png', textures));
// trzy maski jedna pod drugą w jednym pliku: woda i błoto, formy (koleiny, żwir, skała, mech), ślady butów
{
  const parts = await Promise.all(['dno', 'formy', 'slady'].map((name) =>
    sharp(fileURLToPath(new URL(`${name}.png`, textures))).removeAlpha().raw().toBuffer({ resolveWithObject: true })));
  // formy i tak są wygładzane między punktami, więc grubsze stopnie nic nie zmieniają, a plik jest dużo mniejszy
  const steps = [2, 12, 12];
  parts[1].data.forEach((v, i) => (parts[1].data[i] = Math.max(0, Math.min(255, 128 + Math.round((v - 128) / steps[i % 3]) * steps[i % 3]))));
  const { width, height } = parts[0].info;
  await sharp(Buffer.concat(parts.map((p) => p.data)), { raw: { width, height: height * parts.length, channels: 3 } })
    .webp({ lossless: true, effort: 6 }).toFile(fileURLToPath(new URL('../public/model/dno.webp', import.meta.url)));
}

await writePuddles();
await copyFile(fileURLToPath(new URL('krople.json', textures)), fileURLToPath(new URL('../public/model/krople.json', import.meta.url)));

// Grunt: usuwamy trójkąty tam, gdzie jest płasko. Kształt może się zmienić o 6 mm; barwa i światło też
// się liczą, żeby nie zniknęły cienie. Brzegi (styk gęstej i rzadkiej siatki) zostają bez zmian.
{
  const primitive = root.listNodes().find((n) => n.getName() === 'grunt').getMesh().listPrimitives()[0];
  const position = primitive.getAttribute('POSITION');
  const extra = ['NORMAL', 'COLOR_0', '_SWIATLO'].map((n) => primitive.getAttribute(n));
  const weights = [0.15, 0.15, 0.15, 0.25, 0.25, 0.25, 1.5, 1.5, 1.5, 1.5];
  const values = new Float32Array(position.getCount() * weights.length);
  const e = [];
  for (let i = 0; i < position.getCount(); i++) {
    let c = i * weights.length;
    for (const [k, a] of extra.entries()) { a.getElement(i, e); for (let j = 0; j < (k === 2 ? 4 : 3); j++) values[c++] = e[j]; }
  }
  const before = Uint32Array.from(primitive.getIndices().getArray());
  const [after, error] = MeshoptSimplifier.simplifyWithAttributes(
    before, Float32Array.from(position.getArray()), 3, values, weights.length, weights.map((w) => w * 0.05), null, 0, 0.006, ['LockBorder', 'ErrorAbsolute']);
  primitive.getIndices().setArray(after);
  console.log(`grunt: ${before.length / 3} -> ${after.length / 3} trójkątów, błąd ${(error * 1000).toFixed(1)} mm`);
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
const heights = fileURLToPath(new URL('piaskowiec_wysokosc.png', textures));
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
  meshopt({ encoder: MeshoptEncoder, level: 'high', quantizePosition: 16 }) // przy 14 bitach tafla wody skakałaby co 7 mm,
);
await io.write(output, document);

const mb = async (file) => `${((await stat(file)).size / 1e6).toFixed(2)} MB`;
const instanced = root.listNodes().filter((n) => n.getExtension(EXTMeshGPUInstancing.EXTENSION_NAME)).length;
const collision = root.listNodes().some((n) => n.getName() === 'collision');
console.log(`${await mb(input)} -> ${await mb(output)}, grup instancji: ${instanced}, collision: ${collision}`);
if (!instanced || !collision) throw new Error('Zgubione instancje albo obiekt "collision"');

/** Zbiera kałuże z maski dna (czerwony > 0,5 to woda), a wysokość tafli z gruntu, póki siatka jest jeszcze gęsta. */
async function writePuddles() {
  const { data, info } = await sharp(mask).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  const { width: W, height: H, channels } = info;
  const id = new Int32Array(W * H);
  const puddles = [];
  for (let start = 0; start < W * H; start++) {
    if (id[start] || data[start * channels] <= 128) continue;
    const cells = [start];
    id[start] = puddles.length + 1;
    for (let i = 0; i < cells.length; i++) {
      const c = cells[i], col = c % W;
      for (const n of [col > 0 ? c - 1 : -1, col < W - 1 ? c + 1 : -1, c - W, c + W])
        if (n >= 0 && n < W * H && !id[n] && data[n * channels] > 128) id[n] = id[start], cells.push(n);
    }
    puddles.push({ cells, heights: [] });
  }
  const at = (c) => [((c % W) + 0.5) * 120 / W - 60, (Math.floor(c / W) + 0.5) * 90 / H - 45];
  const node = root.listNodes().find((n) => n.getName() === 'grunt');
  const position = node.getMesh().listPrimitives()[0].getAttribute('POSITION');
  const [tx, ty, tz] = node.getWorldTranslation();
  for (let i = 0, p = []; i < position.getCount(); i++) {
    position.getElement(i, p);
    const k = id[Math.floor((p[2] + tz + 45) / 90 * H) * W + Math.floor((p[0] + tx + 60) / 120 * W)];
    if (k) puddles[k - 1].heights.push(p[1] + ty);
  }
  const out = puddles.filter((p) => p.heights.length).map(({ cells, heights }) => {
    heights.sort((a, b) => a - b);
    // punkty jak najdalej od siebie, żeby opisały także długą, wąską kałużę
    const points = [at(cells[cells.length >> 1])];
    const far = (c) => Math.min(...points.map((q) => Math.hypot(at(c)[0] - q[0], at(c)[1] - q[1])));
    while (points.length < 8) {
      const next = cells.reduce((best, c) => (far(c) > best[0] ? [far(c), c] : best), [0.9, -1])[1];
      if (next < 0) break;
      points.push(at(next));
    }
    const round = (v, n) => Number(v.toFixed(n));
    return { y: round(heights[heights.length >> 1], 4), area: round(cells.length * 10800 / (W * H), 2), points: points.map((p) => p.map((v) => round(v, 2))) };
  });
  await writeFile(fileURLToPath(new URL('../public/model/kaluze.json', import.meta.url)), JSON.stringify(out));
  console.log(`kałuże: ${out.length}, tafla od ${Math.min(...out.map((p) => p.y))} do ${Math.max(...out.map((p) => p.y))} m`);
}
