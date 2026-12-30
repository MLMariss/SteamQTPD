// test_filters.mjs — the table's two-line tags, the phone's one-line shelves, and the Co-op /
// Cross-platform / Steam Workshop filters (ARCHITECTURE.md §9.6, §11).
//
// Same setup as test_search.mjs: the REAL index.html in Chromium with every JSON layer absent, then
// a small synthetic catalogue put in its place, so nothing here depends on the live data.
//
//     npm install playwright
//     node test_filters.mjs

import { chromium } from "playwright";
import http from "http"; import fs from "fs"; import path from "path";

const ROOT = process.env.RD_ROOT || process.cwd();
const srv = http.createServer((req, res) => {
  const f = path.join(ROOT, decodeURIComponent(req.url.split("?")[0]));
  if (!f.endsWith("index.html") || !fs.existsSync(f)) { res.writeHead(404); res.end("nope"); return; }
  res.writeHead(200, { "Content-Type": "text/html" });
  res.end(fs.readFileSync(f));
});
await new Promise(r => srv.listen(8097, r));
const URL0 = "http://127.0.0.1:8097/index.html";

let fails = 0;
const check = (ok, name) => { console.log((ok ? "  ok:   " : "  FAIL: ") + name); if (!ok) fails++; };
const same = (a, b, name) => check(JSON.stringify(a) === JSON.stringify(b), `${name}${JSON.stringify(a) === JSON.stringify(b) ? "" : ` — got ${JSON.stringify(a)}, want ${JSON.stringify(b)}`}`);

const browser = await chromium.launch();
const errs = [];
async function open(viewport, query = "") {
  const page = await browser.newPage({ viewport });
  page.on("pageerror", e => errs.push(String(e)));
  await page.route(u => !u.href.startsWith("http://127.0.0.1:8097/"), r => r.abort());
  await page.goto(URL0 + query, { waitUntil: "networkidle" });
  await page.waitForFunction(() => typeof state !== "undefined" && state.data && state.data.games.length > 0);
  await page.evaluate(() => {
    const TAGS = ["Sandbox", "Action RPG", "Exploration", "Massively Multiplayer", "War", "Character Customization",
                  "PvP", "Crafting", "First-Person", "Open World", "Strategy", "Fantasy", "Atmospheric", "Co-op"];
    // 1 online + cross-platform + Workshop, 2 same screen, 3 online, 4 none, 5 no Steam data at all
    const cats = { 1: [38, 27, 30], 2: [39], 3: [38], 4: [2] };
    window.HAS_PICS = true;
    state.data.games = [1, 2, 3, 4, 5].map(id => {
      const set = new Set(cats[id] || []);
      return { appid: id, title: "Game " + id, url: "#", release_ts: 1600000000, rating_pct: 90, review_count: 5000,
               price_initial: 10, price_final: 10, discount_pct: 0, len: 20 + id, len_n: 100,
               tags: id === 4 ? ["War"] : id === 2 ? ["Massively Multiplayer", ...TAGS.filter(t => t !== "Massively Multiplayer")] : TAGS,
               ...(cats[id] ? { catSet: set, pics_coop_online: set.has(38), pics_coop_couch: set.has(39),
                                pics_xplat: set.has(27), pics_ws: set.has(30) } : {}) };
    });
    update();
  });
  return page;
}
// One entry per row: what of its tag cell can be seen.
const rows = page => page.evaluate(() => [...document.querySelectorAll("tbody tr")].filter(r => r.querySelector(".tags")).map(r => {
  const cell = r.querySelector('td[data-label="Tags"]').getBoundingClientRect();
  const seen = [...r.querySelectorAll(".tags > *")].filter(e => e.offsetParent)
    .sort((a, b) => a.offsetTop - b.offsetTop || a.offsetLeft - b.offsetLeft);          // reading order on screen
  const more = r.querySelector(".tagrest");
  return { id: +more.dataset.tagsopen, lines: new Set(seen.map(e => e.offsetTop)).size, height: r.offsetHeight,
           tags: seen.filter(e => e.dataset.tag).map(e => e.textContent), total: r.querySelectorAll("[data-tag]").length,
           more: more.offsetParent ? more.textContent : "", tip: more.title,
           cut: seen.some(e => e.getBoundingClientRect().right > cell.right + 0.5) };
}));

console.log("\n== table: tags on two lines ==");
const page = await open({ width: 1366, height: 900 });
for (const w of [1366, 1500, 1588, 1625, 1920, 2560]) {
  await page.setViewportSize({ width: w, height: 900 });
  await page.waitForTimeout(150);
  const R = await rows(page);
  check(R.every(r => r.lines <= 2), `${w}px: never more than two lines`);
  check(R.every(r => !r.cut), `${w}px: no chip runs past the column`);
  check(R.every(r => r.more === (r.tags.length < r.total ? `+${r.total - r.tags.length}` : "")), `${w}px: +N counts exactly what is hidden`);
  check(R.every(r => r.tags.length >= 1), `${w}px: every row shows at least one tag`);
}
await page.setViewportSize({ width: 1500, height: 900 });
await page.waitForTimeout(150);
let R = await rows(page);
check(R.find(r => r.id === 4).more === "", "a game with one tag has no +N");
check(R.find(r => r.id === 1).tip.includes("Atmospheric"), "hovering +N names the hidden tags");
await page.click('[data-tagsopen="1"]');
let o = (await rows(page)).find(r => r.id === 1);
check(o.tags.length === 14 && o.more === "less", "clicking +N opens the full list");
await page.evaluate(() => render());
o = (await rows(page)).find(r => r.id === 1);
check(o.tags.length === 14, "...and it stays open when the list is redrawn");
await page.click('[data-tagsopen="1"]');
check((await rows(page)).find(r => r.id === 1).lines <= 2, "clicking again folds it");
await page.evaluate(() => cycleTag("atmospheric", 1));
await page.waitForTimeout(200);
R = await rows(page);
check(R.length > 0 && R.every(r => r.tags[0] === "Atmospheric"), "a tag being filtered on comes first, never behind +N");
await page.evaluate(() => { state.tagsInc.clear(); update(); });
await page.click("#tagsTh");
check((await rows(page)).every(r => r.more === "" && !r.tags.length), "collapsing the column hides the tags and +N");
await page.click("#tagsTh");
check((await rows(page)).some(r => r.more), "reopening it brings them back");
await page.setViewportSize({ width: 1100, height: 900 });
await page.waitForTimeout(250);
check((await rows(page)).filter(r => r.id === 1).every(r => r.tags.length === 14 && r.more === ""), "cards still show every tag, without +N");
await page.close();

console.log("\n== filters: Co-op, Cross-platform, Steam Workshop ==");
const f = await open({ width: 1500, height: 900 });
const ids = p => p.evaluate(() => visibleGames().map(g => g.appid).sort());
const click = sel => f.evaluate(s => document.querySelector(s).click(), sel);
const query = () => decodeURIComponent(new URL(f.url()).search);
await click('[data-coop="online"]'); same(await ids(f), [1, 3], "Online");
check(query().includes("coop=online"), "...is in the link");
await click('[data-coop="couch"]'); same(await ids(f), [2], "Same screen");
await click('[data-coop="any"]'); same(await ids(f), [1, 2, 3, 4, 5], "Any");
await click('[data-flag="xplat"][data-val="only"]'); same(await ids(f), [1], "Cross-platform Only");
await click('[data-flag="xplat"][data-val="hide"]'); same(await ids(f), [2, 3, 4, 5], "Cross-platform Exclude keeps games Steam says nothing about");
await click('[data-flag="xplat"][data-val="any"]');
await click('[data-flag="ws"][data-val="only"]'); same(await ids(f), [1], "Steam Workshop Only");
await click('[data-coop="online"]');
const text = p => p.evaluate(() => document.querySelector("#filterSummary").textContent);
check(/online co-op/.test(await text(f)) && /has Workshop/.test(await text(f)), "each one shows as a chip in the Showing line");
const link = query();
check(link.includes("flags=ws") && link.includes("coop=online"), `both are in the link (${link})`);
await click(".sumreset"); same(await ids(f), [1, 2, 3, 4, 5], "Reset clears them");
check(await f.evaluate(() => document.querySelector('[data-coop="any"]').getAttribute("aria-pressed") === "true"
  && document.querySelector('[data-flag="ws"][data-val="any"]').getAttribute("aria-pressed") === "true"), "...and their buttons");
const again = await open({ width: 1500, height: 900 }, link);
same(await ids(again), [1], "opening that link gives the same list");
check(await again.evaluate(() => document.querySelector('[data-coop="online"]').getAttribute("aria-pressed") === "true"), "...with the button lit");
await again.close(); await f.close();
const junk = await open({ width: 1500, height: 900 }, "?coop=nonsense");
same(await ids(junk), [1, 2, 3, 4, 5], "an unknown coop= value filters nothing");
check(await junk.evaluate(() => {      // the tag panel's own "+N more" buttons, whose class is .tagmore
  const b = document.createElement("button"); b.className = "tagmore"; document.body.append(b);
  return getComputedStyle(b).display !== "none";
}), "the tag panel's '+N more' button is not hidden by the table's styles");
await junk.close();

console.log("\n== price labels and the Lowest price filter ==");
const p = await browser.newPage({ viewport: { width: 1500, height: 900 } });
p.on("pageerror", e => errs.push(String(e)));
await p.route(u => !u.href.startsWith("http://127.0.0.1:8097/"), r => r.abort());
await p.route("**/price_low.json", r => r.fulfill({ json: { from: 20000, ids: [105600, 307550], low: [499, 899], day: [5, 100] } }));
await p.goto(URL0, { waitUntil: "networkidle" });
await p.waitForFunction(() => typeof state !== "undefined" && state.data && state.data.games.length > 0);
same(await p.evaluate(() => [105600, 413150].map(id => { const g = state.data.games.find(x => x.appid === id); return [g.low, g.low_day]; })),
  [[4.99, 20005], [8.99, 20100]], "price_low.json's columns reach the right games");
await p.evaluate(() => {
  // [price now, % off, lowest before] — 1 new low, 2 same low, 3 was cheaper, 4 full price, 5 first
  // sale, 6 never on sale, 7 full price cut to its low, 8 nothing on file, 9 free
  const G = { 1: [5, 50, 6], 2: [6, 40, 6], 3: [7, 30, 6], 4: [10, 0, 6], 5: [8, 20, 0], 6: [10, 0, 0], 7: [6, 0, 6], 8: [9, 10], 9: [null, 0, 6] };
  state.data.games = Object.entries(G).map(([id, [price, pct, low]]) => ({ appid: +id, title: "Game " + id, url: "#", release_ts: 1600000000,
    rating_pct: 90, review_count: 5000, price_initial: 10, price_final: price, discount_pct: pct, discount_end: pct ? NOW() + 9999 : null,
    is_free: +id === 9, len: 20, len_n: 100, tags: ["War"], ...(low === undefined ? {} : { low, low_day: Math.floor(NOW() / 86400) - 185 }) }));
  update();
});
same(await p.evaluate(() => Object.fromEntries([...document.querySelectorAll("tbody tr")].map(r => [r.querySelector("[data-hide]").dataset.hide, (r.querySelector(".plow") || {}).textContent || ""]))),
  { 1: "★new low", 2: "✓at its low", 3: "▲was $6.00", 4: "low $6.00", 5: "1st in 6 mo", 6: "no sale seen", 7: "✓at its low", 8: "", 9: "" }, "each price gets its label");
const tap = sel => p.evaluate(s => document.querySelector(s).click(), sel);
await tap('[data-low="at"]'); same(await ids(p), [1, 2, 7], "At its low includes new lows and full prices at their low");
await tap('[data-low="new"]'); same(await ids(p), [1], "New low");
check(p.url().includes("low=new") && /new low/.test(await text(p)), "...is in the link and the Showing line");
await tap(".sumreset"); same(await ids(p), [1, 2, 3, 4, 5, 6, 7, 8, 9], "Reset clears it");
same(await p.evaluate(() => { const g = state.data.games[0]; g.discount_end = NOW() - 5; expireSaleIfEnded(g, NOW()); return [g.price_final, g.low, lowKind(g)]; }),
  [10, 5, "low"], "a sale that ends while the page is open becomes the low");
await p.evaluate(() => { window.HAS_LOWS = false; state.flags.low = "at"; update(); });
check((await ids(p)).length === 9, "without price_low.json the filter hides nothing");
await p.evaluate(() => { window.HAS_LOWS = true; state.flags.low = "any"; [...document.querySelectorAll("button")].find(b => b.textContent.trim() === "Grid").click(); });
await p.waitForTimeout(200);
await p.evaluate(() => { state.data.games.forEach(g => { if (g.appid === 2) g.low = 7; }); update(); });
same(await p.evaluate(() => [...document.querySelectorAll(".gcard")].filter(c => c.querySelector(".glow")).map(c => +c.dataset.gappid)), [2], "in Grid view only a new low is on the art");
await p.close();

console.log("\n== phone: the shelves are one line ==");
const phone = await open({ width: 412, height: 839 });
const bar = () => phone.evaluate(() => { const h = document.querySelector("#presetBar"), lit = h.querySelector('[aria-pressed="true"]');
  const b = h.getBoundingClientRect(), l = lit && lit.getBoundingClientRect();
  return { height: h.offsetHeight, left: Math.round(h.scrollLeft), more: h.scrollWidth > h.clientWidth + 100, fade: !h.classList.contains("at-end"),
           litInView: !!l && l.left >= b.left - 1 && l.right <= b.right + 1, wide: document.documentElement.scrollWidth > innerWidth }; });
await phone.evaluate(() => {
  PRESETS = Array.from({ length: 10 }, (_, i) => ({ id: "p" + i, label: "Shelf number " + i, blurb: "", query: "minscore=" + (i === 9 ? 80 : 60) + "&adult=hide&per=" + (10 + i) }));
  renderPresets();
});
let b = await bar();
check(b.height < 50 && b.more, `one line that scrolls (${b.height}px)`);
check(!b.wide, "the page itself does not scroll sideways");
check(b.fade, "a fade shows there is more");
await phone.evaluate(() => { document.querySelector("#presetBar").scrollLeft = 200; renderPresets(); });
check((await bar()).left === 200, "a redraw keeps the row where the reader left it");
await phone.evaluate(() => { document.querySelector("#presetBar").scrollLeft = 99999; });
await phone.waitForTimeout(150);
check(!(await bar()).fade, "the fade goes at the end");
await phone.evaluate(() => { document.querySelector("#presetBar").scrollLeft = 0; applyPreset("p9"); });
await phone.waitForTimeout(300);
check((await bar()).litInView, "a shelf that lights up is scrolled into view");
await phone.close();

check(errs.length === 0, `no uncaught JS errors (${errs.join(" | ") || 0})`);
await browser.close();
srv.close();
console.log(fails ? `\n${fails} CHECKS FAILED` : "\nALL CHECKS PASSED");
process.exit(fails ? 1 : 0);
