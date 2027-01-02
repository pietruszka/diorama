/**
 * Maluje pokój widoczny nad ramą: web/public/model/pokoj.webp.
 * Panorama 360 x 180 stopni (środek = północ), od razu nieostra, jak tło w zdjęciu z bliska. Wystarcza mały plik.
 * Okna stoją po stronie słońca z src/mood.json, więc cienie w dioramie zgadzają się z pokojem.
 *   npm run paint-room
 */
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';

const W = 2048, H = 1024, BLUR = 9;
let seed = 11;
const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
/** Azymut (0 = północ, 90 = wschód) i kąt nad horyzontem na piksele. */
const X = (azimuth) => (azimuth / 360 + 0.5) * W;
const Y = (elevation) => (0.5 - elevation / 180) * H;
const box = (a0, a1, e0, e1, colour) => `<rect x="${X(a0)}" y="${Y(e1)}" width="${X(a1) - X(a0)}" height="${Y(e0) - Y(e1)}" fill="${colour}"/>`;

const parts = [`<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#dcdddc"/><stop offset=".20" stop-color="#d2d1ce"/><stop offset=".235" stop-color="#beb9b1"/>
  <stop offset=".5" stop-color="#aba397"/><stop offset="1" stop-color="#857b6e"/></linearGradient></defs>
  <rect width="${W}" height="${H}" fill="url(#g)"/>`];

// okna na południowym zachodzie: białe niebo za szybą, szprosy i parapet
for (const a of [-166, -118]) {
  parts.push(box(a - 2, a + 40, 3, 47, '#cdc7bd'), box(a, a + 38, 5, 45, '#ffffff'));
  parts.push(box(a + 18, a + 20, 5, 45, '#c4bdb1'), box(a, a + 38, 30, 31.5, '#c4bdb1'));
}
// regały z książkami: na wprost startu (wschód) i na północy
const BOOKS = ['#8f8a78', '#6d5a48', '#a3937b', '#5f6a62', '#93705a', '#b5aa95', '#56616b'];
for (const [a0, a1, top] of [[84, 138, 40], [-44, 8, 34]]) {
  parts.push(box(a0, a1, -4, top, '#75644f'));
  for (let e = 0; e < top - 6; e += 11) {
    for (let a = a0 + 2; a < a1 - 4; ) {
      const wide = 1.4 + random() * 2.6;
      if (random() > 0.12) parts.push(box(a, a + wide, e, e + 6.5 + random() * 2.5, BOOKS[Math.floor(random() * BOOKS.length)]));
      a += wide + 0.2;
    }
  }
}
// obrazek na ścianie i lampa pod sufitem
parts.push(box(34, 58, 13, 31, '#6b5a47'), box(36, 56, 15, 29, '#c9c5b8'), box(40, 52, 17, 23, '#8b9580'));
parts.push(`<ellipse cx="${X(168)}" cy="${Y(54)}" rx="150" ry="34" fill="#8e8a80"/><ellipse cx="${X(168)}" cy="${Y(51)}" rx="120" ry="20" fill="#fff6e2"/>`);

const sharpPicture = await sharp(Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}">${parts.join('')}</svg>`)).removeAlpha().png().toBuffer();
// dokładamy po kawałku z drugiej strony, żeby rozmycie nie zostawiło szwu na południu
const wide = await sharp(sharpPicture).extend({ left: 64, right: 64, extendWith: 'repeat' }).blur(BLUR).toBuffer();
const output = fileURLToPath(new URL('../public/model/pokoj.webp', import.meta.url));
const { size } = await sharp(await sharp(wide).extract({ left: 64, top: 0, width: W, height: H }).toBuffer())
  .resize(W / 2, H / 2).webp({ quality: 88 }).toFile(output);
console.log(`pokoj.webp: ${(size / 1000).toFixed(0)} kB`);
