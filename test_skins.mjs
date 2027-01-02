// test_skins.mjs — the skins under Display (skins.css): the switch works, is remembered, holds on all
// five pages, and every skin sets every colour and keeps its text readable.
//
// Same setup as test_layout.mjs: the REAL pages in Chromium with every JSON layer absent, and on the
// main page a small synthetic catalogue.
//
//     npm install playwright
//     node test_skins.mjs

import { chromium } from "playwright";
import http from "http"; import fs from "fs"; import path from "path";

const ROOT = process.env.RD_ROOT || process.cwd();
const PAGES = ["index.html", "stats.html", "players.html", "monitor.html", "how-it-works.html"];
const srv = http.createServer((req, res) => {
  const name = req.url.split("?")[0].slice(1);
  if (!PAGES.includes(name) && name !== "skins.css") { res.writeHead(404); res.end("nope"); return; }
  res.writeHead(200, { "Content-Type": name.endsWith(".css") ? "text/css" : "text/html" });
  res.end(fs.readFileSync(path.join(ROOT, name)));
});
await new Promise(r => srv.listen(8094, r));
const BASE = "http://127.0.0.1:8094/";

let fails = 0;
const check = (ok, name) => { console.log((ok ? "  ok:   " : "  FAIL: ") + name); if (!ok) fails++; };
const none = (list, name) => check(!list.length, name + (list.length ? ` — ${list.slice(0, 6).join("; ")}` : ""));

const browser = await chromium.launch(), errs = [];
const context = async (opts = { viewport: { width: 1600, height: 1000 } }) => {
  const c = await browser.newContext(opts);
  await c.route(u => !u.href.startsWith(BASE), r => r.abort());
  c.on("page", p => p.on("pageerror", e => errs.push(String(e))));
  return c;
};
const main = async (c, query = "") => {
  const p = await c.newPage();
  await p.goto(BASE + "index.html" + query, { waitUntil: "networkidle" });
  await p.waitForFunction(() => typeof state !== "undefined" && state.data && state.data.games.length > 0);
  await p.evaluate(() => {
    const now = NOW(), day = 86400;
    state.data.games = Array.from({ length: 101 }, (_, i) => ({
      appid: 1000 + i, url: "#", title: "Game " + i, release_ts: now - 300 * day, last_update_ts: now - 14 * day, upd_c90: 3, upd_c365: 9,
      rating_pct: i, review_count: 5000, recent_pct: i, recent_count: 300, recent_scraped_at: now, wr: i, wr_steam: i, wr_n: 3000, span_days: 300,
      price_initial: 20, price_final: 10, discount_pct: 50, discount_end: now + 4 * day,
      pt_up: 6000, pt_nup: 900, pt_down: 600, pt_ndown: 50, len: 100, len_n: 900, tags: ["Strategy", "War"],
    }));
    _gameIdx = null; computeFullCounts(); update();
  });
  await p.waitForTimeout(80);
  return p;
};
const ground = p => p.evaluate(() => getComputedStyle(document.body).backgroundColor);
const lit = p => p.evaluate(() => [...document.querySelectorAll('#skinSwitch [aria-pressed="true"]')].map(b => b.dataset.setskin).join());
const pick = async (p, name) => {
  if (!await p.isVisible("#skinSwitch")) await p.click('.fbg[data-fm="display"] > .fb:visible, #dispMenu > summary:visible');
  await p.click(`#skinSwitch [data-setskin="${name}"]`); await p.waitForTimeout(60);
};
const SKINS = ["graphite", "slate", "navy", "light"];
const css = fs.readFileSync(path.join(ROOT, "skins.css"), "utf-8");

console.log("\n== the switch ==");
const c = await context(), p = await main(c), url = p.url(), seen = {};
check(await lit(p) === "graphite", "a first visit is Graphite");
for (const k of SKINS) { await pick(p, k); seen[k] = await ground(p); check(await lit(p) === k, `${k}: its button is the lit one`); }
check(new Set(Object.values(seen)).size === SKINS.length, "each skin has its own background");
check(p.url() === url, "a skin is not part of the address");
check(SKINS.slice(1).every(k => css.includes(`:root[data-skin="${k}"]`)), "every button has its block in skins.css");

console.log("\n== remembered, on all five pages ==");
for (const k of ["light", "graphite"]) {
  await pick(p, k);
  const other = await Promise.all(PAGES.map(async f => {
    const q = await c.newPage(); await q.goto(BASE + f, { waitUntil: "domcontentloaded" }); const g = await ground(q); await q.close(); return g === seen[k] ? "" : `${f} ${g}`;
  }));
  none(other.filter(Boolean), `${k}: all five pages open in it`);
}

console.log("\n== every skin is complete and readable ==");
// What a page's own :root sets for colour, a skin must set too, or a dark value shines through in Light.
const names = s => [...s.matchAll(/(--[a-z0-9-]+):#/g)].map(m => m[1]);
const own = f => names(/:root\{[^}]*\}/.exec(fs.readFileSync(path.join(ROOT, f), "utf-8"))[0]);
const block = k => names(new RegExp(`:root\\[data-skin="${k}"\\]\\{[^}]*\\}`).exec(css)[0]);
const SHARED = ["--shade", "--s1", "--s2", "--s3", "--pos1", "--pos2", "--neg1", "--neg2", "--mid", "--critical", "--up", "--down"];    // made for either ground, or set by Light alone
for (const k of SKINS.slice(1)) none(PAGES.flatMap(own).filter(n => !SHARED.includes(n) && !block(k).includes(n)), `${k}: sets every colour the pages use`);
none(["--shade", "--up", "--down"].filter(n => !block("light").includes(n)), "light: and the ones made for a dark ground");

// Every text colour in the table on its real background, 4.5:1 (WCAG AA). Text faded on purpose (old data) is left out.
const faint = p => p.evaluate(() => {
  const cv = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  const px = c => { cv.clearRect(0, 0, 1, 1); cv.fillStyle = c; cv.fillRect(0, 0, 1, 1); const d = cv.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const lum = c => c.slice(0, 3).map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4).reduce((n, v, i) => n + v * [.2126, .7152, .0722][i], 0);
  const over = (a, b) => [0, 1, 2].map(i => a[i] * a[3] + b[i] * (1 - a[3])).concat(1), out = new Set();
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) {
    const e = w.currentNode.parentElement; if (!w.currentNode.data.trim() || !e.offsetWidth || e.closest(".gart, .thumb, script, style, noscript, :disabled")) continue;
    const up = []; let op = 1; for (let x = e; x; x = x.parentElement) { const s = getComputedStyle(x); up.unshift(px(s.backgroundColor)); op *= s.opacity; }
    if (op < 1 || getComputedStyle(e).visibility !== "visible") continue;
    const bg = up.reduce((b, c) => over(c, b), [0, 0, 0, 1]), a = lum(over(px(getComputedStyle(e).color), bg)), b = lum(bg), r = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
    if (r < 4.5) out.add(`${e.tagName.toLowerCase()}.${String(e.className).split(" ")[0]} ${r.toFixed(2)} "${w.currentNode.data.trim().slice(0, 12)}"`);
  }
  return [...out];
});
await p.evaluate(() => { state.pageSize = 101; render(); });
for (const k of SKINS) for (const scheme of ["spectrum", "rarity"]) {
  await pick(p, k); await p.evaluate(s => setRatingScheme(s), scheme); await p.waitForTimeout(60);
  none(await faint(p), `${k}, ${scheme}: text stands out 4.5:1 (${await p.evaluate(() => document.querySelectorAll("tbody tr").length)} scores)`);
}

console.log("\n== on a phone ==");
const ph = await context({ viewport: { width: 390, height: 800 }, isMobile: true, hasTouch: true }), q = await main(ph);
await pick(q, "light");
check(await ground(q) === seen.light, "the switch is in the Display menu and works");
check(await q.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "nothing runs off the side");

none(errs, "no script errors");
await browser.close(); srv.close();
console.log(fails ? `\n${fails} CHECKS FAILED` : "\nALL PASS"); process.exit(fails ? 1 : 0);
