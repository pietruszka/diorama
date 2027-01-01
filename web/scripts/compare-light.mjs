/**
 * Zdjęcia porównawcze światła: zawsze te same miejsca i ten sam kierunek patrzenia.
 *   npm run compare-light -- teraz            zapisuje wynik/swiatlo/teraz-<miejsce>.jpg
 *   npm run compare-light -- dawne "nastroj=dawne"   to samo z parametrem w adresie
 *   npm run compare-light -- zestaw            składa serie obok siebie: porownanie-<miejsce>.jpg
 * Zdjęcia wymagają działającego `npm run preview`.
 */
import { mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import sharp from 'sharp';

const [label, query = ''] = process.argv.slice(2);
if (!label) throw new Error('Podaj nazwę serii, np. "przed"');
const OUT = fileURLToPath(new URL('../../wynik/swiatlo/', import.meta.url));
await mkdir(OUT, { recursive: true });

/** Współrzędne mapy: skąd (x, y, wysokość), na co (x, y, wysokość). */
const SPOTS = {
  start: [21.4, 21.98, 4.4, 39.3, 28.2, 5.4],
  przejscie: [70.1, 31.2, 3.8, 69.6, 38, 5.6],
  'srodek-kladki': [67, 50.4, 3.5, 59.5, 47, 6.5],
  korytarz: [61.7, 66.6, 1.1, 61.6, 58, 3.5],
  nawis: [61.7, 63.5, 1.3, 59.8, 61.5, 4.6],
  mech: [44.4, 12.7, 1.6, 47.6, 9.2, 2.4],
  las: [112.6, 31.2, 1.2, 117, 22, 5],
};

if (label === 'zestaw') {
  const W = 960, H = 600, BAR = 44;
  const series = [['przed', 'Przed zmianami'], ['szkic', 'Szkic: pochmurno'], ['teraz', 'Teraz: mokra skała, mech, lekka mgła']];
  await Promise.all(Object.keys(SPOTS).map(async (spot) => {
    const layers = await Promise.all(series.map(async ([id, title], i) => [
      { input: await sharp(`${OUT}${id}-${spot}.jpg`).resize(W, H).toBuffer(), left: i * W, top: BAR },
      { input: Buffer.from(`<svg width="${W}" height="${BAR}"><text x="16" y="30" font-family="Helvetica" font-size="24" fill="#fff">${title}</text></svg>`), left: i * W, top: 0 },
    ]));
    await sharp({ create: { width: 3 * W, height: H + BAR, channels: 3, background: '#26301f' } })
      .composite(layers.flat()).jpeg({ quality: 86 }).toFile(`${OUT}porownanie-${spot}.jpg`);
  }));
  process.exit(0);
}

const browser = await chromium.launch({ channel: process.env.CHANNEL ?? 'chrome', args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist'] });
const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
let failed = false;
page.on('console', (m) => ['error', 'warning'].includes(m.type()) && (failed = true, console.log('konsola:', m.text())));
page.on('pageerror', (e) => (failed = true, console.log('wyjątek:', e.message)));
await page.goto(`${process.env.URL ?? 'http://localhost:4173'}/?debug&ostro&${query}`);
await page.waitForSelector('#start-button:enabled', { timeout: 60000 });
await page.click('#start-button');
await page.addStyleTag({ content: '#prompt, #crosshair, #debug { display: none !important }' });
for (const [name, spot] of Object.entries(SPOTS)) {
  const aim = () => page.evaluate(([x, y, h, tx, ty, th]) => {
    const { player } = window.diorama;
    if (h !== null) player.teleport(x - 60, h, y - 45);
    player.yaw = Math.atan2(-(tx - x), -(ty - y));
    player.pitch = Math.atan2(th - player.position.y - 1.7, Math.hypot(tx - x, ty - y));
  }, spot);
  await aim();
  await page.waitForTimeout(500); // gracz opada na ziemię
  spot[2] = null;
  await aim();
  await page.waitForTimeout(900);
  await page.screenshot({ path: `${OUT}${label}-${name}.jpg`, quality: 88 });
  console.log(name, (await page.textContent('#debug')).replace('\n', '  '));
}
await browser.close();
process.exit(failed ? 1 : 0);
