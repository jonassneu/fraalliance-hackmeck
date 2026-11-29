// Takes the README pictures of the start page.
//   node web/shot.mjs [page.html] [out dir] [clock, ISO time]
// defaults: site/index.html, assets/screenshots, the page's own clock. A fixed clock shows the page as it was then.
import { chromium } from 'playwright-core';
import { existsSync, readdirSync } from 'fs';
import { homedir } from 'os';
import path from 'path';
import { fileURLToPath, pathToFileURL } from 'url';

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const [file = path.join(repo, 'site', 'index.html'), out = path.join(repo, 'assets', 'screenshots'), clock] = process.argv.slice(2);
function chrome() {
  if (process.env.CHROME_PATH) return process.env.CHROME_PATH;
  const pw = path.join(homedir(), '.cache', 'ms-playwright');
  const dir = existsSync(pw) && readdirSync(pw).filter(d => /^chromium-\d+$/.test(d)).sort().pop();
  const own = dir && path.join(pw, dir, 'chrome-linux64', 'chrome');
  return [own, '/opt/google/chrome/chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/google-chrome'].find(p => p && existsSync(p));
}
const browser = await chromium.launch({ executablePath: chrome(), args: ['--no-sandbox'] });
async function open(w, h, scale, scheme = 'light') {
  const phone = Math.min(w, h) < 600;
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: scheme, deviceScaleFactor: scale, isMobile: phone, hasTouch: phone, timezoneId: 'Europe/Berlin', locale: 'en-GB' });
  const page = await ctx.newPage();
  page.on('pageerror', e => console.log('PAGEERROR:', e.message));
  if (clock) await page.clock.install({ time: new Date(clock) });
  await page.goto(pathToFileURL(path.resolve(file)).href);
  if (clock) await page.clock.runFor(500);
  await page.waitForTimeout(1800);   // the plane has arrived
  return page;
}
const save = async (page, name) => { await page.screenshot({ path: path.join(out, name) }); console.log(name); await page.context().close(); };
// a finger on the hours: the hour under it is read out
async function finger(page, frac) {
  const cdp = await page.context().newCDPSession(page);
  const [x, y] = await page.evaluate(f => { const r = document.getElementById('l-d').getBoundingClientRect(), p = document.getElementById('l-p').getBoundingClientRect(); return [r.left + r.width * f, p.top + p.height / 2]; }, frac);
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: x - 24, y, id: 1 }] });
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y, id: 1 }] });
  await page.waitForTimeout(300);
}

let p = await open(1280, 800, 1.5);
await save(p, 'start-desktop.png');
p = await open(390, 844, 2);
await save(p, 'start-phone.png');
p = await open(390, 844, 2);
await p.evaluate(() => scrollTo(0, document.getElementById('tl').getBoundingClientRect().top + scrollY - 28));
await finger(p, 0.56);
await save(p, 'start-phone-hours.png');
p = await open(844, 390, 2, 'dark');   // full screen on a phone lying on its side, in the dark colours
await p.click('#full'); await p.waitForTimeout(400);
await finger(p, 0.6);
await save(p, 'start-full.png');
await browser.close();
