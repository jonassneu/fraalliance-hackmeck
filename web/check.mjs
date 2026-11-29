// Checks the start page (site/index.html) in a real browser, on phone and desk sizes, light and dark.
//   node web/check.mjs [page.html]        run after every change to fra/simplepage.py; exits non-zero on a failure
// Layout: nothing wider than the screen, no text cut off or on top of other text, the time ruler's labels apart.
// Behaviour: the light / dark button, a finger reading an hour and letting go, the keyboard, full screen and every
// way out of it, and a new forecast arriving while in full screen.
// Needs playwright-core (npm ci in web/) and Chrome or Chromium: CHROME_PATH, else the Playwright cache, else the system's.
import { chromium } from 'playwright-core';
import { existsSync, readdirSync, readFileSync } from 'fs';
import { homedir } from 'os';
import path from 'path';
import { fileURLToPath } from 'url';

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const file = path.resolve(process.argv[2] || path.join(repo, 'site', 'index.html'));
const html = readFileSync(file, 'utf8');
function chrome() {
  if (process.env.CHROME_PATH) return process.env.CHROME_PATH;
  const pw = path.join(homedir(), '.cache', 'ms-playwright');
  const dir = existsSync(pw) && readdirSync(pw).filter(d => /^chromium-\d+$/.test(d)).sort().pop();
  const own = dir && path.join(pw, dir, 'chrome-linux64', 'chrome');
  return [own, '/opt/google/chrome/chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/google-chrome'].find(p => p && existsSync(p));
}
const exe = chrome();
if (!exe) { console.error('no Chrome or Chromium found; set CHROME_PATH'); process.exit(2); }

const SIZES = [[320, 568], [360, 780], [390, 844], [768, 1024], [1024, 768], [1280, 800], [1440, 900], [1920, 1080]];
const URL0 = 'https://fra.test/';
const fails = [];
let passed = 0;
const check = (where, name, cond, detail = '') => { if (cond) passed++; else fails.push(`${where}: ${name}${detail ? ' (' + detail + ')' : ''}`); };

// what the layout looks like right now, measured in the page
const measure = () => {
  const vis = e => { const s = getComputedStyle(e), b = e.getBoundingClientRect(); return s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.01 && b.width > 0 && b.height > 0; };
  const box = e => { const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width, h: b.height }; };
  const tl = document.getElementById('tl'), full = tl.classList.contains('full'), scope = full ? tl : document.body;
  const out = { full, wide: document.documentElement.scrollWidth - innerWidth, vw: innerWidth, vh: innerHeight, cut: [], clash: [], lanes: [] };
  // text that runs out of the screen or out of its own box
  for (const e of scope.querySelectorAll('p,h1,dt,dd,b,i,span,td,th,a,button')) {
    if (!vis(e) || !e.textContent.trim() || e.closest('#map svg')) continue;
    const b = box(e);
    if (b.l < -0.5 || b.r > innerWidth + 0.5) out.cut.push(`${e.id || e.className || e.tagName} "${e.textContent.trim().slice(0, 24)}" ${b.l.toFixed(0)}..${b.r.toFixed(0)}`);
  }
  // the ruler: labels apart from each other, the picked hour's time not on top of one
  const labs = [...document.querySelectorAll('#axis i, #axis .tip.on')].filter(vis).map(e => ({ text: e.textContent, ...box(e) })).sort((a, b) => a.l - b.l);
  labs.forEach((a, k) => { const b = labs[k + 1]; if (b && b.l < a.r + 2) out.clash.push(`${a.text} | ${b.text}`); });
  const marks = [...document.querySelectorAll('#marks i')].filter(vis).map(e => ({ text: e.textContent, ...box(e) })).sort((a, b) => a.l - b.l);
  marks.forEach((a, k) => { const b = marks[k + 1]; if (b && b.l < a.r + 2) out.clash.push(`${a.text} | ${b.text}`); });
  out.labels = labs.length;
  // every lane starts and ends where the direction lane does, and so does the ruler
  const ref = box(document.getElementById('l-d'));
  for (const id of ['l-p', 'l-o', 'l-w', 'l-r', 'axis', 'grid']) { const b = box(document.getElementById(id)); if (Math.abs(b.l - ref.l) > 0.6 || Math.abs(b.r - ref.r) > 0.6) out.lanes.push(`${id} ${b.l.toFixed(1)}..${b.r.toFixed(1)} vs ${ref.l.toFixed(1)}..${ref.r.toFixed(1)}`); }
  out.ref = ref;
  if (full) { const b = box(tl); out.cover = b.l === 0 && b.t === 0 && Math.abs(b.w - innerWidth) < 1 && Math.abs(b.h - innerHeight) < 1; out.scroll = tl.scrollHeight - tl.clientHeight; }
  // lane names and values do not sit on top of each other or on the lanes
  const caps = [...document.querySelectorAll('#lanes .cap')].filter(vis);
  for (const c of caps) { const [n, v] = [c.querySelector('span'), c.querySelector('b')].map(box); const side = getComputedStyle(c).flexDirection === 'column';
    if (!side && v.w > 0 && v.l < n.r + 4) out.clash.push(`${c.textContent.slice(0, 30)}: name and value touch`); }
  out.dir = box(document.getElementById('dir')); out.main = box(document.querySelector('main'));
  return out;
};
const state = () => ({ theme: document.documentElement.dataset.theme || '', bg: getComputedStyle(document.body).backgroundColor, stored: localStorage.getItem('fra-theme'),
  label: document.getElementById('theme').getAttribute('aria-label'), meta: [...document.querySelectorAll('meta[name=theme-color]')].map(m => m.content).join(','),
  full: document.getElementById('tl').classList.contains('full'), fs: !!document.fullscreenElement, lock: document.documentElement.classList.contains('lock'),
  fbl: document.getElementById('full').getAttribute('aria-label'), when: document.getElementById('when').textContent, cur: document.getElementById('cur').classList.contains('on'),
  tip: document.getElementById('tip').classList.contains('on') ? document.getElementById('tip').textContent : '', nextT: document.getElementById('next-t').textContent });

function layout(where, m) {
  check(where, 'nothing is wider than the screen', m.wide <= 0, `${m.wide} px`);
  check(where, 'no text runs out of the screen', !m.cut.length, m.cut.slice(0, 3).join('; '));
  check(where, 'no labels on top of each other', !m.clash.length, m.clash.slice(0, 3).join('; '));
  check(where, 'lanes and ruler share one time axis', !m.lanes.length, m.lanes.slice(0, 2).join('; '));
  check(where, 'the ruler names at least three times', m.labels >= 3, `${m.labels}`);
  if (m.full) { check(where, 'full screen covers the window', m.cover); if (m.vh >= 360) check(where, 'full screen needs no scrolling', m.scroll <= 0, `${m.scroll} px`); }
}

const browser = await chromium.launch({ executablePath: exe, args: ['--no-sandbox'] });
for (const scheme of ['light', 'dark']) for (const [w, h] of SIZES) {
  const phone = w < 600, where = `${w}x${h} ${scheme}`;
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: scheme, isMobile: phone, hasTouch: phone });
  let served = html;
  await ctx.route(URL0 + '**', r => r.fulfill({ contentType: 'text/html; charset=utf-8', body: served }));
  const page = await ctx.newPage(), errs = [];
  page.on('pageerror', e => errs.push(e.message)); page.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  await page.goto(URL0); await page.waitForTimeout(350);
  layout(where, await page.evaluate(measure));
  const m0 = await page.evaluate(measure);
  check(where, 'the answer fits its column', m0.dir.r <= m0.main.r + 0.5, `${m0.dir.r.toFixed(0)} > ${m0.main.r.toFixed(0)}`);
  for (const n of [12, 24]) { await page.click(`#pick button[data-n="${n}"]`); layout(`${where}, ${n} h`, await page.evaluate(measure)); }
  await page.click('#tz button[data-z=UTC]'); await page.click('#pick button[data-n="48"]'); layout(`${where}, UTC`, await page.evaluate(measure));
  await page.click('#tz button[data-z="Europe/Berlin"]');

  // reading an hour
  await page.evaluate(() => document.getElementById('l-p').scrollIntoView({ block: 'center' }));
  const at = async f => page.evaluate(f => { const r = document.getElementById('l-d').getBoundingClientRect(), p = document.getElementById('l-p').getBoundingClientRect(); return [r.left + r.width * f, p.top + p.height / 2]; }, f);
  if (phone) {
    const cdp = await ctx.newCDPSession(page), touch = (type, x, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y, id: 1 }] });
    const [x, y] = await at(0.3);
    await touch('touchStart', x, y); for (let i = 1; i <= 8; i++) { await touch('touchMove', x + i * 9, y); await page.waitForTimeout(12); }
    let s = await page.evaluate(state);
    check(where, 'a finger reads an hour', s.cur && /^\d\d:00$/.test(s.tip) && /\d\d:00–\d\d:00/.test(s.when), JSON.stringify(s.when));
    layout(`${where}, reading`, await page.evaluate(measure));
    await touch('touchEnd'); await page.waitForTimeout(1000); s = await page.evaluate(state);
    check(where, 'letting go springs back within a second', !s.cur && !s.tip && !/–/.test(s.when), s.when);
  } else {
    const [x, y] = await at(0.62);
    await page.mouse.move(x, y); let s = await page.evaluate(state);
    check(where, 'the pointer reads an hour', s.cur && /^\d\d:00$/.test(s.tip) && /\d\d:00–\d\d:00/.test(s.when), s.when);
    layout(`${where}, reading`, await page.evaluate(measure));
    await page.mouse.move(5, 5); s = await page.evaluate(state);
    check(where, 'leaving the lanes lets go', !s.cur && !/–/.test(s.when), s.when);
  }
  await page.focus('#lanes'); await page.keyboard.press('ArrowRight'); await page.keyboard.press('ArrowRight');
  const picked = (await page.evaluate(state)).when; await page.keyboard.press('Escape');
  check(where, 'arrow keys read an hour, Escape lets go', /–/.test(picked) && !/–/.test((await page.evaluate(state)).when), picked);

  // light / dark
  const sys = scheme === 'dark', other = sys ? 'light' : 'dark', BG = { dark: 'rgb(0, 0, 0)', light: 'rgb(255, 255, 255)' };
  let s = await page.evaluate(state);
  check(where, 'starts in the system colours', !s.theme && s.bg === BG[scheme], s.bg);
  await page.click('#theme'); s = await page.evaluate(state);
  check(where, 'the button switches the colours and remembers', s.theme === other && s.bg === BG[other] && s.stored === other && s.label === (sys ? 'Dark mode' : 'Light mode'), JSON.stringify(s));
  layout(`${where}, switched to ${other}`, await page.evaluate(measure));
  await page.reload(); await page.waitForTimeout(250); s = await page.evaluate(state);
  check(where, 'the choice survives a reload', s.theme === other && s.bg === BG[other]);
  await page.click('#theme'); s = await page.evaluate(state);
  check(where, 'choosing the system colours hands the choice back', !s.theme && s.stored === null && s.bg === BG[scheme]);

  // full screen, and every way out
  await page.click('#full'); await page.waitForTimeout(250); s = await page.evaluate(state);
  check(where, 'the button opens full screen', s.full && s.lock && s.fbl === 'Leave full screen');
  layout(`${where}, full screen`, await page.evaluate(measure));
  for (const n of [12, 24]) { await page.click(`#pick button[data-n="${n}"]`); layout(`${where}, full screen ${n} h`, await page.evaluate(measure)); }
  await page.click('#pick button[data-n="48"]');
  await page.click('#full'); await page.waitForTimeout(300); s = await page.evaluate(state);
  check(where, 'the button leaves full screen', !s.full && !s.lock && !s.fs);
  await page.click('#full'); await page.waitForTimeout(200); await page.keyboard.press('Escape'); await page.waitForTimeout(300);
  check(where, 'Escape leaves full screen', !(await page.evaluate(state)).full);
  await page.click('#full'); await page.waitForTimeout(200); await page.goBack(); await page.waitForTimeout(300);
  check(where, 'the back button leaves full screen and stays on the page', !(await page.evaluate(state)).full && page.url() === URL0, page.url());
  // a new forecast while in full screen: drawn in place
  await page.click('#full'); await page.waitForTimeout(200);
  const stay = /"od_now":25\b/.test(html) ? 0.98 : 0.02;   // the next forecast: no change of direction at all
  served = html.replace(/"issue":"([^"]+)"/, (_, t) => `"issue":"${new Date(Date.parse(t) + 36e5).toISOString()}"`).replace(/"p25":[0-9.]+/g, `"p25":${stay}`);
  await page.evaluate(() => { Date.now = (n => () => n + 3 * 36e5)(Date.now()); document.dispatchEvent(new Event('visibilitychange')); });
  await page.waitForTimeout(500); s = await page.evaluate(state);
  check(where, 'a new forecast arrives without leaving full screen', s.full && s.nextT === 'None', s.nextT);
  check(where, 'no script errors', !errs.length, errs.slice(0, 2).join(' | '));
  await ctx.close();
}
// a phone lying on its side in full screen: names beside the lanes, everything on one screen
for (const scheme of ['light', 'dark']) {
  const where = `780x360 ${scheme}, full screen`;
  const ctx = await browser.newContext({ viewport: { width: 780, height: 360 }, colorScheme: scheme, isMobile: true, hasTouch: true });
  await ctx.route(URL0 + '**', r => r.fulfill({ contentType: 'text/html; charset=utf-8', body: html }));
  const page = await ctx.newPage(); await page.goto(URL0); await page.waitForTimeout(300);
  await page.click('#full'); await page.waitForTimeout(250);
  const m = await page.evaluate(measure); layout(where, m);
  check(where, 'the hours get most of the width', m.ref.w >= 0.6 * m.vw, `${m.ref.w.toFixed(0)} of ${m.vw}`);
  await ctx.close();
}
await browser.close();
for (const f of fails) console.log('FAIL ' + f);
console.log(`${passed} checks passed, ${fails.length} failed (${path.relative(repo, file)})`);
process.exit(fails.length ? 1 : 0);
