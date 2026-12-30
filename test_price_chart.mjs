// test_price_chart.mjs — the price chart that opens from a price label (ARCHITECTURE.md §7.1).
//
// Same setup as test_filters.mjs: the REAL index.html in Chromium, no data files except the two the
// price history needs, and a small synthetic catalogue.
//
//     npm install playwright
//     node test_price_chart.mjs

import { chromium } from "playwright";
import http from "http"; import fs from "fs"; import path from "path";

const ROOT = process.env.RD_ROOT || process.cwd();
const srv = http.createServer((req, res) => {
  const f = path.join(ROOT, decodeURIComponent(req.url.split("?")[0]));
  if (!f.endsWith("index.html") || !fs.existsSync(f)) { res.writeHead(404); res.end("nope"); return; }
  res.writeHead(200, { "Content-Type": "text/html" });
  res.end(fs.readFileSync(f));
});
await new Promise(r => srv.listen(8096, r));
const ORIGIN = "http://127.0.0.1:8096/";

let fails = 0;
const check = (ok, name) => { console.log((ok ? "  ok:   " : "  FAIL: ") + name); if (!ok) fails++; };
const same = (a, b, name) => check(JSON.stringify(a) === JSON.stringify(b), `${name}${JSON.stringify(a) === JSON.stringify(b) ? "" : ` — got ${JSON.stringify(a)}, want ${JSON.stringify(b)}`}`);

const DAY = 86400, T = Math.floor(Date.now() / 1000 / DAY), F = T - 184;       // the log starts 184 days ago
// Game: [step, price, full price, % off, ...] and what prices.json says now: [price, full, % off, low].
const GAMES = {
  20:  { log: [0, 500, 2000, 75, 10, 2000, 2000, 0, 90, 3000, 3000, 0, 54, 1500, 3000, 50, 10, 3000, 3000, 0], live: [30, 30, 0, 5] },   // dearer now
  30:  { log: [0, 1000, 1000, 0, 183, 1000, 1000, 0], live: [4, 10, 60, 0] },                          // a sale the log has not seen yet
  40:  { log: [0, 1000, 1000, 0, 50, -1, 0, 0, 100, 800, 800, 0], live: [8, 8, 0, 0] },                // not sold for 100 days
  50:  { log: [0, 1000, 1000, 0], live: [10, 10, 0, 0] },                                              // never moved
  60:  { log: [0, 7000, 7000, 0, 20, 6000, 10000, 40, 10, 7000, 7000, 0, 50, 3500, 7000, 50, 14, 7000, 7000, 0], live: [70, 70, 0, 35] },   // the Deluxe on sale, then the game
  70:  { log: [0, 2000, 2000, 0, 170, 1800, 3000, 40], live: [18, 30, 40, 0] },                        // a different full price, sale still on
};
const browser = await chromium.launch();
const errs = [];
let served = 0, broken = false;
async function open(opts) {
  const page = await browser.newPage(opts);
  page.on("pageerror", e => errs.push(String(e)));
  await page.route(u => !u.href.startsWith(ORIGIN), r => r.abort());
  await page.route("**/price_hist/*.json", r => {
    served++;
    if (broken) return r.fulfill({ status: 404, body: "" });
    const n = +r.request().url().match(/(\d+)\.json/)[1];
    const g = Object.fromEntries(Object.entries(GAMES).filter(([a]) => Math.floor(a / 10) % 256 === n).map(([a, v]) => [a, v.log]));
    return r.fulfill({ json: { from: F, to: T - 1, g } });
  });
  await page.goto(ORIGIN + "index.html", { waitUntil: "networkidle" });
  await page.waitForFunction(() => typeof state !== "undefined" && state.data && state.data.games.length > 0);
  await page.evaluate(G => {
    window.HAS_LOWS = true;
    state.data.games = Object.entries(G).map(([a, { live: [price, full, pct, low] }]) => ({ appid: +a, title: `Game <${a}>`, url: "#",
      release_ts: 1600000000, rating_pct: 90, review_count: 5000, len: 20, len_n: 100, tags: ["War"], is_free: false,
      price_final: price, price_initial: full, discount_pct: pct, discount_end: pct ? NOW() + 99999 : null, low, low_day: Math.floor(NOW() / 86400) - 175 }));
    _gameIdx = null;
    update();
  }, GAMES);
  return page;
}
const up = p => p.evaluate(() => document.querySelector("#popHost").classList.contains("on"));
const panel = p => p.evaluate(() => { const e = document.querySelector("#popover"), q = s => [...e.querySelectorAll(s)].map(x => x.textContent);
  return { title: q(".ph-t")[0], read: (q(".ph-read")[0] || ""), facts: q(".ph-f > div"), list: [...e.querySelectorAll("li")].map(l => l.lastChild.textContent), text: e.textContent,
           lines: ((e.querySelector("svg path:nth-of-type(2)") || { getAttribute: () => "" }).getAttribute("d").match(/M/g) || []).length, low: q(".ph-low")[0] }; });
const click = async (p, id) => { await p.locator(`.plow[data-ph="${id}"]`).first().click(); await p.waitForSelector("#popover .ph-f, #popover .ph-s:last-child"); await p.waitForTimeout(120); };

console.log("\n== the chart ==");
const page = await open({ viewport: { width: 1500, height: 900 } });
await click(page, 20);
let c = await panel(page);
check(await up(page) && c.title === "Game <20>", "a click on the label opens it, with the title as plain text");
check(/^\$30\.00 now\. It was \$5\.00, last on /.test(c.read), `it leads with the price now and the low (${c.read})`);
same(c.list, ["$30.00", "$15.00 (−50%)", "$30.00", "$20.00", "$5.00 (−75%)"], "the list has every price, newest first");
check(/^2 sales/.test(c.facts[0]) && c.facts[0].includes("on sale 11% of days"), `sales and days on sale (${c.facts[0]})`);
check(c.facts[1] === "−75%deepest cut" && /^\$30\.00full price, up from \$20\.00 on /.test(c.facts[2]), "deepest cut, and the full price's last change");
check(c.low === "$5.00" && c.lines === 1, "one unbroken line, its lowest price labelled");
check(!(await page.evaluate(() => document.querySelector(".uitip").classList.contains("show"))), "the label's tooltip does not stay behind it");
const svg = await page.locator("#popover svg").boundingBox();
await page.mouse.move(svg.x + svg.width * 0.4, svg.y + 60); await page.waitForTimeout(60);
check(/^\$20\.00 · /.test((await panel(page)).read), "pointing at the line names that price and its dates");
await page.mouse.move(5, 5); await page.waitForTimeout(60);
check(/ now\. /.test((await panel(page)).read), "...and leaving it goes back");
await page.focus("#popover svg");
await page.keyboard.press("ArrowLeft"); const last = (await panel(page)).read;
await page.keyboard.press("ArrowLeft"); const before = (await panel(page)).read;
check(/^\$30\.00 · .*now$/.test(last) && /^\$15\.00 \(−50%\) · /.test(before), "the arrow keys step through the changes");
await page.keyboard.press("Escape");
check(!(await up(page)) && await page.evaluate(() => document.activeElement.dataset.ph) === "20", "Esc closes it and gives the focus back to the label");
const n = served;
await click(page, 20); check(served === n, "a second look needs no second download");
await page.mouse.click(1400, 850); check(!(await up(page)), "a click outside closes it");

await click(page, 30); c = await panel(page);
same(c.list, ["$4.00 (−60%)", "$10.00", "$10.00"], "a sale that started since the log's last day is on the chart");
check(/^1 sale/.test(c.facts[0]) && c.low === "$4.00", "...and counted");
await page.keyboard.press("Escape");
await click(page, 40); c = await panel(page);
check(c.lines === 2 && c.list.length === 2, "the line breaks while a game was not sold");
await page.keyboard.press("Escape");
await click(page, 50); c = await panel(page);
check(/^No sales/.test(c.facts[0]) && c.low === undefined && c.list.length === 1, "a price that never moved: a flat line, no low");
await page.keyboard.press("Escape");
await click(page, 60); c = await panel(page);
same(c.list, ["$70.00", "$35.00 (−50%)", "$70.00", "$60.00 (another edition, −40% of $100.00)", "$70.00"], "a bigger edition's sale is named as one");
check(/^1 sale/.test(c.facts[0]) && c.facts[0].includes("on sale 8% of days") && c.facts[1] === "−50%deepest cut" && c.facts[2] === "$70.00full price", "...and counts neither as the game's sale nor as its full price");
check(await page.evaluate(() => (document.querySelector(".ph-dash").getAttribute("d").match(/M/g) || []).length) === 1 && /Dashed: a bigger edition/.test(c.text), "...it is dashed, and the panel says why");
const s60 = await page.locator("#popover svg").boundingBox();
await page.mouse.click(s60.x + 200, s60.y + 60);
check(await page.evaluate(() => getComputedStyle(document.querySelector("#popover svg")).outlineStyle) === "none", "a click on the chart draws no frame around it");
await page.keyboard.press("ArrowLeft");
check(await page.evaluate(() => getComputedStyle(document.querySelector("#popover svg")).outlineStyle) === "solid", "...the keyboard still gets one");
await page.keyboard.press("Escape");
await click(page, 70); c = await panel(page);
check(c.list[0] === "$18.00 (−40% of $30.00)" && c.facts[2] === "$30.00full price, usually $20.00", "while such a sale runs, both full prices are shown");
await page.keyboard.press("Escape");
broken = true;
await page.evaluate(() => PH_CACHE.clear());
await click(page, 20);
check(/couldn't be loaded/.test((await panel(page)).text), "a failed download says so");
await page.keyboard.press("Escape");
broken = false;
await click(page, 20); check((await panel(page)).list.length === 5, "...and the next click tries again");
await page.close();

console.log("\n== on a phone ==");
const phone = await open({ viewport: { width: 360, height: 640 }, hasTouch: true, isMobile: true });
await phone.evaluate(() => { const g = state.data.games.find(x => x.appid === 30); g.low = 6; update(); });
await phone.locator('.glow[data-ph="30"]').tap(); await phone.waitForSelector("#popover .ph-f");
check(await up(phone) && !(await phone.evaluate(() => document.querySelector(".gcard.open"))), "a tap on 'new low' opens the chart, not the card");
const fits = () => phone.evaluate(() => { const r = document.querySelector("#popover").getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight; });
await phone.waitForTimeout(100); check(await fits(), "it fits the screen");
await phone.locator("#popover summary").tap(); await phone.waitForTimeout(150); check(await fits(), "...with the list open too");
await phone.locator("#popover .ph-x").tap(); check(!(await up(phone)), "✕ closes it");
await phone.locator('.gcard[data-gappid="20"] .gmeta').tap(); await phone.locator('.gcard[data-gappid="20"] .gi-ph').tap(); await phone.waitForSelector("#popover .ph-f");
check((await panel(phone)).title === "Game <20>" && await phone.evaluate(() => document.querySelector('.gcard[data-gappid="20"]').classList.contains("open")), "the Price row of an opened card opens it, and the card stays open");
const top = () => phone.evaluate(() => Math.round(document.querySelector("#popover svg").getBoundingClientRect().top));
const steady = [];
for (const id of [20, 60]) {
  await phone.evaluate(id => openPrice(id, document.querySelector(`[data-ph="${id}"]`)), id); await phone.waitForTimeout(200);
  const t0 = await top(), box = await phone.locator("#popover svg").boundingBox();
  for (const x of [0.15, 0.3, 0.6, 0.9]) { await phone.touchscreen.tap(box.x + box.width * x, box.y + 60); await phone.waitForTimeout(40); steady.push(await top() - t0); }
}
check(steady.every(d => d === 0), `the chart stays put while a finger moves along it (${steady})`);
await phone.close();

check(errs.length === 0, `no uncaught JS errors (${errs.join(" | ") || 0})`);
await browser.close();
srv.close();
console.log(fails ? `\n${fails} CHECKS FAILED` : "\nALL CHECKS PASSED");
process.exit(fails ? 1 : 0);
