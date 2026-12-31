/**
 * Zrzuty ekranu i test przejścia w prawdziwej przeglądarce (bez okna): komputer i telefon.
 *   npm run build && npm run preview     (w jednym terminalu)
 *   npm run screenshots                  (w drugim), wynik w wynik/zrzuty/
 */
import { mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { chromium, devices } from 'playwright';

const URL_BASE = process.env.URL ?? 'http://localhost:4173';
const OUT = fileURLToPath(new URL('../../wynik/zrzuty/', import.meta.url));
await mkdir(OUT, { recursive: true });

const browser = await chromium.launch({ channel: process.env.CHANNEL ?? 'chrome', args: ['--use-angle=metal', '--enable-gpu', '--ignore-gpu-blocklist'] });
const problems = [];
const check = (name, ok, info = '') => {
  console.log(`${ok ? 'OK ' : 'ŹLE'} ${name} ${info}`);
  if (!ok) problems.push(name);
};

async function open(options, label) {
  const page = await (await browser.newContext(options)).newPage();
  page.on('console', (m) => ['error', 'warning'].includes(m.type()) && check(`konsola ${label}`, false, m.text()));
  page.on('pageerror', (e) => check(`wyjątek ${label}`, false, e.message));
  await page.goto(`${URL_BASE}/?debug`);
  await page.waitForSelector('#start-button:enabled', { timeout: 60000 });
  return page;
}
const state = (page) => page.evaluate(() => {
  const { player, mode } = window.diorama;
  return { ...player.position, yaw: player.yaw, mode: mode() };
});
/** Przenosi gracza w pobliże miejsca (mapa) i ustawia wzrok. */
const place = (page, x, y, h, tx, ty, th) => page.evaluate(([x, y, h, tx, ty, th]) => {
  const { player } = window.diorama;
  player.teleport(x - 60, h, y - 45);
  player.yaw = Math.atan2(-(tx - x), -(ty - y));
  player.pitch = Math.atan2(th - player.position.y - 1.7, Math.hypot(tx - x, ty - y));
}, [x, y, h, tx, ty, th]);

let measured; // telefony ruszają dopiero po pomiarze tempa chodu, żeby nie zabierać mocy karty
const speedMeasured = new Promise((resolve) => (measured = resolve));

async function desktop() {
  const page = await open({ viewport: { width: 1440, height: 900 } }, 'komputer');
  const shot = (name) => page.screenshot({ path: `${OUT}komputer-${name}.jpg`, quality: 85 });
  await page.waitForTimeout(800);
  await shot('1-ekran-startowy');
  await page.click('#start-button');
  await page.waitForTimeout(800);
  await shot('2-start');
  const a = await state(page);
  await page.keyboard.down('KeyW');
  await page.waitForTimeout(3000);
  await page.keyboard.up('KeyW');
  const b = await state(page);
  const walked = Math.hypot(b.x - a.x, b.z - a.z);
  check('chód ok. 1,6 m/s', walked > 3.8 && walked < 5.4, `${walked.toFixed(2)} m w 3 s`);
  await page.waitForTimeout(700);
  console.log('   licznik (sam komputer):', (await page.textContent('#debug')).split('\n')[0]);
  measured();
  await shot('3-chodzenie');

  await place(page, 70.4, 27.2, 3.8, 70, 34, 4.6);
  await page.waitForTimeout(300);
  await shot('4-znacznik');
  await page.keyboard.down('KeyW');
  await page.waitForSelector('#prompt:visible', { timeout: 8000 });
  await page.keyboard.up('KeyW');
  await page.waitForTimeout(600);
  await shot('5-podpowiedz');
  await page.keyboard.press('KeyE');
  await page.waitForTimeout(1800);
  await shot('6-karta');
  const c = await state(page);
  await page.keyboard.down('KeyW');
  await page.waitForTimeout(500);
  await page.keyboard.up('KeyW');
  const d = await state(page);
  check('podczas czytania ruch stoi', c.mode === 'reading' && Math.hypot(d.x - c.x, d.z - c.z) < 0.01);
  check('kursor zwolniony', await page.evaluate(() => document.pointerLockElement === null));
  await page.keyboard.press('KeyE');
  await page.waitForTimeout(500);
  check('po zamknięciu spacer trwa', (await state(page)).mode === 'walking' && await page.isHidden('#card'));
  check('kursor znów przejęty', await page.evaluate(() => document.pointerLockElement !== null));

  // klawisz N przechodzi przez wszystkie nastroje i wraca do pierwszego, spacer trwa dalej
  const moods = [];
  for (let i = 0; i < 3; i++) {
    await page.keyboard.press('KeyN');
    await page.waitForTimeout(500);
    moods.push(new URL(page.url()).searchParams.get('nastroj'));
  }
  check('klawisz N zmienia światło', moods.join() === 'slonce,dawne,pochmurno' && (await state(page)).mode === 'walking', moods.join());

  // każdy punkt widokowy: podpowiedź się pojawia, karta ma treść
  const points = await page.evaluate(async () => window.diorama.viewpoints);
  for (const v of points) {
    await place(page, v.position.x + 60, v.position.z + 45, v.position.y + 0.2, v.lookAt.x + 60, v.lookAt.z + 45, v.lookAt.y);
    await page.waitForTimeout(350);
    await shot(`punkt-${v.id}`);
    await page.keyboard.press('KeyE');
    await page.waitForTimeout(100);
    check(`karta: ${v.id}`, (await page.textContent('#card-title')) === v.title && await page.isVisible('#card'));
    await page.keyboard.press('Escape');
    await page.waitForTimeout(150);
    check(`Esc zamyka: ${v.id}`, await page.isHidden('#card'));
  }
}

async function phone(name, options) {
  await speedMeasured;
  const page = await open(options, name);
  const shot = (n) => page.screenshot({ path: `${OUT}${name}-${n}.jpg`, quality: 85, scale: 'css' });
  const { width, height } = page.viewportSize();
  await page.waitForTimeout(500);
  await shot('1-ekran-startowy');
  await page.tap('#start-button');
  await page.waitForTimeout(500);
  const touch = await page.context().newCDPSession(page);
  const send = (type, points) => touch.send('Input.dispatchTouchEvent', { type, touchPoints: points });
  const jx = width * 0.22, jy = height * 0.78;
  const a = await state(page);
  await send('touchStart', [{ x: jx, y: jy, id: 1 }]);
  await send('touchMove', [{ x: jx, y: jy - 90, id: 1 }]);
  await page.waitForTimeout(1500);
  await shot('2-joystick');
  const b = await state(page);
  const run = Math.hypot(b.x - a.x, b.z - a.z);
  check(`${name}: pełne wychylenie to bieg`, run > 3.2, `${run.toFixed(2)} m`);
  await send('touchStart', [{ x: jx, y: jy - 90, id: 1 }, { x: width * 0.75, y: height * 0.5, id: 2 }]);
  await send('touchMove', [{ x: jx, y: jy - 90, id: 1 }, { x: width * 0.75 - 80, y: height * 0.5, id: 2 }]);
  await send('touchEnd', []);
  await page.waitForTimeout(200);
  const c = await state(page);
  check(`${name}: prawa połowa obraca widok`, Math.abs(c.yaw - b.yaw) > 0.2);
  check(`${name}: strona się nie przewija`, await page.evaluate(() => scrollY === 0 && visualViewport.scale === 1));
  await place(page, 70.1, 30.4, 3.8, 69.8, 36, 5);
  await page.waitForSelector('#prompt:visible');
  await page.waitForTimeout(600);
  await shot('3-podpowiedz');
  await page.tap('#prompt');
  await page.waitForTimeout(1200);
  await shot('4-karta');
  await page.tap('#card-close');
  await page.waitForTimeout(300);
  check(`${name}: karta zamknięta dotknięciem`, await page.isHidden('#card') && (await state(page)).mode === 'walking');
}

await Promise.all([
  desktop(),
  phone('telefon-pion', devices['iPhone 14']),
  phone('telefon-poziom', devices['Pixel 7 landscape']),
]);
await browser.close();
console.log(problems.length ? `Problemy: ${problems.length}` : 'Wszystko w porządku');
process.exit(problems.length ? 1 : 0);
