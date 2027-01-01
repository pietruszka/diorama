/**
 * Pakuje skany gruntu z wejscie/tekstury/ do web/public/model/ziemia/.
 *
 *   <nazwa>-barwa.avif     kolor: bez dużych plam (kafelek się wtedy nie powtarza w oczach), ze średnią jak
 *                          dotychczasowa ściółka, więc barwy malowane w Blenderze (terrain.py) dalej pasują
 *                          Ciemne szczeliny między ziarnami są już w barwie: policzone tu gładko, z mapy wysokości
 *   <nazwa>-ksztalt.avif   r, g = nachylenie, b = wysokość bez szerokich fal
 *   ...-512.avif           to samo dla telefonu
 */
import { mkdir, stat } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';

/** nazwa u nas -> nazwa w Poly Haven. Rozmiary kafli w metrach są w web/src/rock.ts. */
const SETS = { piasek: 'forrest_sand_01', bloto: 'mud_forest', sciolka: 'forrest_ground_03', zwir: 'rocky_trail' };
const MEAN = [0.226, 0.209, 0.179]; // średnia ściółki z blender/textures.py, liniowo
const PATCHES = 0.8;                // jaką część dużych plam usuwamy
const GAPS = 0.65;                  // jak ciemne są szczeliny między ziarnami
const input = process.env.ZIEMIA ?? fileURLToPath(new URL('../../wejscie/tekstury/', import.meta.url));
const output = fileURLToPath(new URL('../public/model/ziemia/', import.meta.url));

const linear = (v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
const srgb = (v) => (v <= 0.0031308 ? v * 12.92 : 1.055 * v ** (1 / 2.4) - 0.055);
const LINEAR = Float64Array.from({ length: 256 }, (_, i) => linear(i / 255));
const byte = (v) => Math.round(Math.min(Math.max(v, 0), 1) * 255);
const N = 1024;
const read = (file) => sharp(`${input}/${file}`).resize(N, N).removeAlpha().toColourspace('srgb').raw().toBuffer();

/** Rozmycie kafelka z zawijaniem brzegów, żeby dalej pasował sam do siebie. */
async function blurred(pixels, sigma = 110) {
  const pad = Math.min(384, Math.ceil(sigma * 3.5));
  const wide = await sharp(pixels, { raw: { width: N, height: N, channels: 3 } })
    .extend({ top: pad, bottom: pad, left: pad, right: pad, extendWith: 'repeat' }).raw().toBuffer();
  const size = N + 2 * pad;
  const soft = await sharp(wide, { raw: { width: size, height: size, channels: 3 } }).blur(sigma).raw().toBuffer();
  return sharp(soft, { raw: { width: size, height: size, channels: 3 } }).extract({ left: pad, top: pad, width: N, height: N }).raw().toBuffer();
}

/** W skanie błota są zielone rośliny i jasne liście z innego lasu. Gasimy ich kolor, a zostawiamy kształt. */
function plainMud(pixels) {
  for (let i = 0; i < pixels.length; i += 3) {
    const [r, g, b] = [pixels[i], pixels[i + 1], pixels[i + 2]];
    let light = 0.3 * r + 0.59 * g + 0.11 * b;
    if (light > 62) light = 62 + (light - 62) * 0.35;
    const keep = g > r * 0.92 ? 0 : 0.45; // ile własnej barwy zostaje
    [1.22, 0.95, 0.66].forEach((tint, c) => { pixels[i + c] = Math.round(light * tint * (1 - keep) + pixels[i + c] * keep * Math.min(1, 75 / r)); });
  }
}

async function save(name, pixels, quality) {
  for (const [size, suffix] of [[N, ''], [512, '-512']]) {
    const file = `${output}${name}${suffix}.avif`;
    await sharp(pixels, { raw: { width: N, height: N, channels: 3 } }).resize(size, size)
      .avif({ quality, chromaSubsampling: '4:4:4', effort: 6 }).toFile(file);
    console.log(`${name}${suffix}: ${Math.round((await stat(file)).size / 1000)} kB`);
  }
}

await mkdir(output, { recursive: true });
await Promise.all(Object.entries(SETS).map(async ([name, id]) => {
  const [color, normal, height] = await Promise.all(['diff', 'nor_gl', 'disp'].map((kind) => read(`${id}_${kind}_1k.jpg`)));
  if (name === 'bloto') plainMud(color);
  const soft = await blurred(color);
  // wysokość: odejmujemy szerokie fale (dawałyby ciemne pasy) i sprowadzamy rozrzut do stałej wartości
  const [wide, middle, tight] = await Promise.all([blurred(height, 70), blurred(height, 13), blurred(height, 4)]);
  const flat = (at) => height[at] - wide[at] * 0.85;
  let sum = 0, square = 0;
  for (let i = 0; i < height.length; i += 3) { sum += flat(i); square += flat(i) ** 2; }
  const average = sum / (N * N), spread = Math.sqrt(square / (N * N) - average ** 2) || 1;
  const gap = new Float64Array(N * N);   // 1 = tak jak okolica, mniej = szczelina, więcej = wystające ziarno
  for (let i = 0; i < height.length; i += 3) {
    const hollow = (0.5 * (middle[i] - height[i]) + 0.9 * (tight[i] - height[i])) / spread;
    gap[i / 3] = Math.min(Math.max(1 - hollow * GAPS, 0.3), 1.35);
  }

  const even = new Float64Array(color.length);
  const mean = [0, 0, 0];
  for (let i = 0; i < color.length; i++) {
    even[i] = (LINEAR[color[i]] / Math.max(LINEAR[soft[i]], 0.004) ** PATCHES) * gap[Math.floor(i / 3)];
    mean[i % 3] += even[i] / (N * N);
  }
  const out = Buffer.alloc(color.length);
  for (let i = 0; i < out.length; i++) out[i] = byte(srgb((even[i] / mean[i % 3]) * MEAN[i % 3]));
  await save(`${name}-barwa`, out, 52);

  for (let i = 0; i < normal.length; i += 3) normal[i + 2] = byte(0.5 + ((flat(i) - average) / spread) * 0.18);
  await save(`${name}-ksztalt`, normal, 55);
}));
